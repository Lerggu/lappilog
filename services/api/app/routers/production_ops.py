"""Teollinen valmistus (vaihe 4), toiminnot: varasto, laadunvalvonta, pakkaus/kuormat, tarrat, kokoonpano-ohje ja luonnosviennit.
Ks. docs/PRODUCTION.md ja docs/API.md "Vaihe 4". Mikään tässä ei lähetä mitään ulkoiseen järjestelmään."""
from __future__ import annotations

import re
import uuid
from typing import Annotated, Literal, Optional

from fastapi import APIRouter, Body, Depends, Query, Response
from fastapi.responses import Response as RawResponse
from pydantic import Field, StringConstraints
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..auth import Ctx, require_manufacturer_editor, require_production_staff
from ..config import get_settings
from ..db import get_db
from ..db.models import ProductionLabel, Project
from ..errors import ApiError, not_found
from ..ratelimit import heavy_compute
from ..exports import production_csv as pcsv
from ..exports import production_pdf as ppdf
from ..services import inventory as inv
from ..services import logistics as lg
from ..services import production as prod
from ..services import quality as ql
from ..services.audit import audit
from ..validation import In
from .production import Limit, Note, Offset, StepKind, _total

router = APIRouter(prefix="/api/production", tags=["production"])


# ------------------------------------------------------------------ varasto

class ReceiveIn(In):
    kind: Literal["raw", "profile"]
    raw_material_id: Optional[Annotated[str, StringConstraints(max_length=100)]] = None
    profile_id: Optional[Annotated[str, StringConstraints(max_length=100)]] = None
    species: Optional[Literal["pine", "spruce"]] = None
    length_mm: Annotated[float, Field(ge=100, le=30_000)]
    quantity: Annotated[int, Field(ge=1, le=10_000)]      # lisäksi INVENTORY_MAX_QTY_PER_RECEIPT / _PIECES_PER_ORG (409 LIMIT)
    location: Optional[Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]] = None
    batch: Optional[Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]] = None
    note: Optional[Note] = None
    idempotency_key: Optional[Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]] = Field(
        None, description="Esim. lähetteen numero: sama avain toistettuna ei lisää saldoa")


class ScrapIn(In):
    quantity: Annotated[int, Field(ge=1, le=10_000)]
    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=500)]


@router.get("/inventory/items")
def list_items(response: Response, raw_material_id: Optional[str] = Query(None, max_length=100),
               profile_id: Optional[str] = Query(None, max_length=100), species: Optional[Literal["pine", "spruce"]] = None,
               location: Optional[str] = Query(None, max_length=100), min_length_mm: Optional[float] = Query(None, ge=0),
               available_only: bool = False, limit: int = Limit, offset: int = Offset,
               ctx: Ctx = Depends(require_production_staff), db: Session = Depends(get_db)):
    rows, total = inv.list_items(db, ctx, raw_material_id=raw_material_id, profile_id=profile_id, species=species,
                                 location=location, min_length_mm=min_length_mm, available_only=available_only,
                                 limit=limit, offset=offset)
    _total(response, total)
    return rows


@router.post("/inventory/receive")
def receive(body: ReceiveIn, response: Response, ctx: Ctx = Depends(require_production_staff), db: Session = Depends(get_db)):
    """Vastaanotto varastoon (aihio tai profiili). 201 uusi tapahtuma, 200 `duplicate: true` kun `idempotency_key` on jo käytetty."""
    it, dup = inv.receive(db, ctx, body.model_dump())
    db.commit()
    response.status_code = 200 if dup else 201
    return {**inv.item_json(it), "duplicate": dup}


@router.get("/inventory/items/{item_id}")
def get_item(item_id: str, ctx: Ctx = Depends(require_production_staff), db: Session = Depends(get_db)):
    return inv.item_json(inv.load_item(db, ctx, item_id))


@router.post("/inventory/items/{item_id}/scrap")
def scrap_item(item_id: str, body: ScrapIn, ctx: Ctx = Depends(require_manufacturer_editor), db: Session = Depends(get_db)):
    """Hylky: vähentää vapaata saldoa (varattua ei voi hylätä; saldo ei mene negatiiviseksi → 409 INSUFFICIENT_STOCK)."""
    it = inv.scrap(db, ctx, item_id, body.quantity, body.reason)
    db.commit()
    return inv.item_json(it)


@router.get("/inventory/movements")
def list_movements(response: Response, item_id: Optional[uuid.UUID] = None, job_id: Optional[uuid.UUID] = None,
                   limit: int = Limit, offset: int = Offset, ctx: Ctx = Depends(require_production_staff),
                   db: Session = Depends(get_db)):
    rows, total = inv.list_movements(db, ctx, item_id, job_id, limit, offset)
    _total(response, total)
    return rows


class CuttingParamsIn(In):
    kerf_mm: Optional[Annotated[float, Field(ge=0, le=50)]] = None
    end_allowance_mm: Optional[Annotated[float, Field(ge=0, le=500)]] = None
    min_reusable_offcut_mm: Optional[Annotated[float, Field(ge=0, le=12_200)]] = None
    stock_length_mm: Optional[Annotated[float, Field(ge=1000, le=30_000)]] = None


@router.get("/jobs/{job_id}/cutting-plan")
def cutting_plan(job_id: str, use_inventory: bool = True, kerf_mm: Optional[float] = Query(None, ge=0, le=50),
                 end_allowance_mm: Optional[float] = Query(None, ge=0, le=500),
                 min_reusable_offcut_mm: Optional[float] = Query(None, ge=0, le=12_200),
                 stock_length_mm: Optional[float] = Query(None, ge=1000, le=30_000),
                 ctx: Ctx = Depends(require_production_staff), db: Session = Depends(get_db)):
    """Katkaisusuunnitelma (luonnos): varastopätkät ensin (`use_inventory=true`), loput uusille aihioille. Ei varaa mitään.
    Vastaus: `inventory_bars[]`, `new_bars[]`, `summary{to_purchase, inventory_used, reusable_offcuts, …}`. Deterministinen."""
    j = prod.load_job(db, ctx, job_id)
    ov = {k: v for k, v in dict(kerf_mm=kerf_mm, end_allowance_mm=end_allowance_mm,
                                min_reusable_offcut_mm=min_reusable_offcut_mm, stock_length_mm=stock_length_mm).items()
          if v is not None}
    return {**inv.compute_plan(db, ctx, j, ov, use_inventory), "stamp": prod.DRAFT_STAMP}


@router.get("/jobs/{job_id}/stock")
def job_stock(job_id: str, ctx: Ctx = Depends(require_production_staff), db: Session = Depends(get_db)):
    j = prod.load_job(db, ctx, job_id)
    rs = inv.reservations_of(db, j.id)
    return {"reservations": [{"item_id": str(r.item_id), "quantity": r.quantity, "status": r.status} for r in rs],
            "plan": j.cutting_plan, "issued_at": prod.iso(j.stock_issued_at),
            "offcuts_returned_at": prod.iso(j.offcuts_returned_at)}


@router.post("/jobs/{job_id}/stock/reserve")
def reserve_stock(job_id: str, body: CuttingParamsIn = Body(default_factory=CuttingParamsIn),
                  ctx: Ctx = Depends(require_manufacturer_editor), db: Session = Depends(get_db)):
    """Laskee katkaisusuunnitelman varastopätkillä ja varaa käytetyt erät työlle (vain vapautettu/käynnissä oleva työ).
    409 `ALREADY_RESERVED | INSUFFICIENT_STOCK`."""
    j = prod.load_job(db, ctx, job_id, lock=True)
    plan = inv.reserve_for_job(db, ctx, j, {k: getattr(body, k) for k in body.model_fields_set})
    db.commit()
    return {**plan, "stamp": prod.DRAFT_STAMP}


@router.post("/jobs/{job_id}/stock/release-reservation")
def release_reservation(job_id: str, ctx: Ctx = Depends(require_manufacturer_editor), db: Session = Depends(get_db)):
    j = prod.load_job(db, ctx, job_id, lock=True)
    n = inv.release_reservations(db, ctx, j)
    db.commit()
    return {"released_items": n}


@router.post("/jobs/{job_id}/stock/issue")
def issue_stock(job_id: str, ctx: Ctx = Depends(require_manufacturer_editor), db: Session = Depends(get_db)):
    """Otto: varatut kappaleet kulutetaan varastosta (katkaisun on oltava aloitettu)."""
    j = prod.load_job(db, ctx, job_id, lock=True)
    n = inv.issue_for_job(db, ctx, j)
    db.commit()
    return {"issued_items": n}


@router.post("/jobs/{job_id}/stock/return-offcuts")
def return_offcuts(job_id: str, ctx: Ctx = Depends(require_manufacturer_editor), db: Session = Depends(get_db)):
    """Hyödynnettävä ylijäämä takaisin varastoon (uusi erä, source=offcut). Kerran per työ; katkaisun oltava valmis."""
    j = prod.load_job(db, ctx, job_id, lock=True)
    out = inv.return_offcuts(db, ctx, j)
    db.commit()
    return {"returned": out}


# ------------------------------------------------------------------ laadunvalvonta

class InspectionItemIn(In):
    code: Annotated[str, StringConstraints(max_length=50)]
    expected_mm: Optional[Annotated[float, Field(ge=0, le=100_000)]] = None
    measured_mm: Optional[Annotated[float, Field(ge=0, le=100_000)]] = None
    ok: Optional[bool] = None
    note: Optional[Annotated[str, StringConstraints(max_length=500)]] = None


class InspectionIn(In):
    step: StepKind
    log_number: Optional[int] = Field(None, ge=1, le=1_000_000)
    items: list[InspectionItemIn] = Field(max_length=50)
    note: Optional[Note] = None


class DeviationIn(In):
    step: StepKind
    log_number: Optional[int] = Field(None, ge=1, le=1_000_000)
    description: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=2000)]
    severity: Literal["minor", "major", "critical"] = "major"


class DispositionIn(In):
    action: Literal["rework", "reject", "resolve"]
    note: Note


@router.get("/checklists")
def checklists(ctx: Ctx = Depends(require_production_staff)):
    """Tarkistuslistat työvaiheittain. Mittaus-itemit vaativat toleranssin; null → tulos `tolerance_missing` ("toleranssi puuttuu")."""
    return ql.checklists_json()


@router.post("/jobs/{job_id}/inspections", status_code=201)
def create_inspection(job_id: str, body: InspectionIn, ctx: Ctx = Depends(require_production_staff),
                      db: Session = Depends(get_db)):
    """Kirjaa tarkastuksen. Tila: passed | failed | tolerance_missing | incomplete. `failed` avaa poikkeaman automaattisesti
    (vastauksessa `deviation`). Toleranssia ei keksitä: vahvistamaton toleranssi → `tolerance_missing`."""
    j = prod.load_job(db, ctx, job_id)
    insp, dev = ql.create_inspection(db, ctx, j, body.step, body.log_number, [i.model_dump() for i in body.items], body.note)
    db.commit()
    return {**ql.inspection_json(insp, body.log_number), "deviation": ql.deviation_json(dev, body.log_number) if dev else None}


@router.get("/jobs/{job_id}/inspections")
def list_inspections(job_id: str, response: Response, step: Optional[StepKind] = None, limit: int = Limit,
                     offset: int = Offset, ctx: Ctx = Depends(require_production_staff), db: Session = Depends(get_db)):
    rows, total = ql.list_inspections(db, prod.load_job(db, ctx, job_id), step, limit, offset)
    _total(response, total)
    return rows


@router.post("/jobs/{job_id}/deviations", status_code=201)
def create_deviation(job_id: str, body: DeviationIn, ctx: Ctx = Depends(require_production_staff),
                     db: Session = Depends(get_db)):
    j = prod.load_job(db, ctx, job_id)
    d = ql.create_deviation(db, ctx, j, body.step, body.log_number, body.description, body.severity)
    db.commit()
    return ql.deviation_json(d, body.log_number)


@router.get("/jobs/{job_id}/deviations")
def list_deviations(job_id: str, response: Response, status: Optional[Literal["open", "rework", "rejected", "resolved"]] = None,
                    limit: int = Limit, offset: int = Offset, ctx: Ctx = Depends(require_production_staff),
                    db: Session = Depends(get_db)):
    rows, total = ql.list_deviations(db, prod.load_job(db, ctx, job_id), status, limit, offset)
    _total(response, total)
    return rows


@router.post("/deviations/{deviation_id}/disposition")
def deviation_disposition(deviation_id: str, body: DispositionIn, ctx: Ctx = Depends(require_manufacturer_editor),
                          db: Session = Depends(get_db)):
    """Poikkeaman käsittely (ihmisen päätös): `rework` (uusinta), `reject` (hylkäys → uusintavalmistus), `resolve` (ratkaistu).
    open → rework | rejected → resolved; open → resolved."""
    d = ql.deviation_transition(db, ctx, deviation_id, body.action, body.note)
    db.commit()
    return ql.deviation_json(d)


# ------------------------------------------------------------------ pakkaus ja logistiikka

class PackingIn(In):
    max_logs_per_bundle: int = Field(20, ge=1, le=500)
    max_bundle_volume_m3: Optional[Annotated[float, Field(gt=0, le=1000)]] = None
    max_bundle_weight_kg: Optional[Annotated[float, Field(gt=0, le=100_000)]] = None


class LoadPlanIn(In):
    max_length_mm: Optional[Annotated[float, Field(gt=0, le=100_000)]] = None
    max_weight_kg: Optional[Annotated[float, Field(gt=0, le=1_000_000)]] = None
    max_volume_m3: Optional[Annotated[float, Field(gt=0, le=10_000)]] = None


@router.post("/jobs/{job_id}/packing-plan")
def make_packing(job_id: str, body: PackingIn = Body(default_factory=PackingIn),
                 ctx: Ctx = Depends(require_manufacturer_editor), db: Session = Depends(get_db)):
    """Pakkauslista: hirret nippuihin asennusjärjestyksessä (kerros/kerta-raja, enintään N hirttä, valinnaiset tilavuus-/painorajat).
    Paino puuttuu (tiheys null) → `draft` + leima. Korvaa aiemman suunnitelman ja kytkemättömät kuormat."""
    j = prod.load_job(db, ctx, job_id, lock=True)
    out = lg.generate_packing(db, ctx, j, body.max_logs_per_bundle, body.max_bundle_volume_m3, body.max_bundle_weight_kg)
    db.commit()
    return out


@router.get("/jobs/{job_id}/packing-plan")
def get_packing(job_id: str, ctx: Ctx = Depends(require_production_staff), db: Session = Depends(get_db)):
    return lg.packing_json(prod.load_job(db, ctx, job_id))


@router.post("/jobs/{job_id}/load-plan")
def make_loads(job_id: str, body: LoadPlanIn = Body(default_factory=LoadPlanIn),
               ctx: Ctx = Depends(require_manufacturer_editor), db: Session = Depends(get_db)):
    """Kuormasuunnittelu: nipuet kuormiin asennusjärjestyksessä. Rajat (pituus, paino, tilavuus) pyynnöstä tai oletuksena
    asetuksista (`limits_source: default_example`). Rajan ylittävä nippu → `over_limit`."""
    j = prod.load_job(db, ctx, job_id, lock=True)
    out = lg.generate_loads(db, ctx, j, body.model_dump())
    db.commit()
    return out


@router.get("/jobs/{job_id}/load-plan")
def get_loads(job_id: str, ctx: Ctx = Depends(require_production_staff), db: Session = Depends(get_db)):
    return lg.loads_json(db, prod.load_job(db, ctx, job_id))


@router.post("/jobs/{job_id}/load-plan/link-shipments", status_code=201)
def link_shipments(job_id: str, ctx: Ctx = Depends(require_manufacturer_editor), db: Session = Depends(get_db)):
    """Luo jokaisesta kuormasta vaiheen 3 toimituksen (`planned`, huomautus "Kuorma n/N"; näkyy asiakkaalle).
    Tilauksen oltava vahvistettu/tuotannossa. Ei lähetä mitään."""
    j = prod.load_job(db, ctx, job_id)
    from ..services import projects as psvc
    psvc.get_project(db, ctx, str(j.project_id), for_update=True)
    j = prod.load_job(db, ctx, job_id, lock=True)
    out = lg.link_shipments(db, ctx, j)
    db.commit()
    return {"loads": out}


# ------------------------------------------------------------------ tarrat, kokoonpano-ohje, luonnosviennit

def _safe(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9_-]+", "_", name).strip("_")[:60] or "tyo"


def _attach(body: bytes, ctype: str, filename: str, version: int) -> RawResponse:
    return RawResponse(content=body, media_type=ctype, headers={
        "Content-Disposition": f'attachment; filename="{filename}"', "X-Project-Version": str(version),
        "Cache-Control": "no-store"})


@router.get("/jobs/{job_id}/labels.pdf")
def labels_pdf(job_id: str, layout: Literal["a4", "roll"] = "a4", offset: int = Query(0, ge=0, le=100_000),
               limit: Optional[int] = Query(None, ge=1, le=ppdf.MAX_LABELS_PER_PDF),
               lang: Optional[Literal["fi", "sv", "en", "de"]] = Query(None, description="Dokumentin kieli (oletus: käyttäjän kieli, vaihe 5)"),
               ctx: Ctx = Depends(require_production_staff), db: Session = Depends(get_db)):
    """QR-tarrat PDF:nä (a4: 3×8 / sivu, roll: 60×35 mm / tarra). QR = `{PUBLIC_BASE_URL}/q/<token>` – ei henkilötietoja.
    Luonnostilassa (työ ei vapautettu) jokaisessa tarrassa leima "LUONNOS – ei valmistukseen".
    SEC-040: raskas → `heavy_compute`-portti (503 BUSY ruuhkassa); enintään `LABELS_PDF_MAX_PER_REQUEST` (oletus 2000) tarraa /
    pyyntö, sivutus `offset`/`limit` (assembly_order, number); vastauksessa X-Total-Count, X-Labels-Offset, X-Labels-Count."""
    j = prod.load_job(db, ctx, job_id)
    p = db.get(Project, j.project_id)
    cap = min(get_settings().LABELS_PDF_MAX_PER_REQUEST, ppdf.MAX_LABELS_PER_PDF)
    lim = min(limit or cap, cap)
    total = prod.label_total(db, j.id)
    labels = db.scalars(select(ProductionLabel).where(ProductionLabel.job_id == j.id)
                        .order_by(ProductionLabel.assembly_order, ProductionLabel.number).limit(lim).offset(offset)).all()
    data = [{"number": l.number, "log_id": l.log_id, "wall_id": l.wall_id, "floor_id": l.floor_id, "course": l.course,
             "assembly_order": l.assembly_order, "token": l.token} for l in labels]
    draft = j.status not in ("released", "in_progress", "completed")
    with heavy_compute():
        pdf = ppdf.labels_pdf(job_number=j.number, project_name=p.name, version=j.version, labels=data,
                              base_url=get_settings().PUBLIC_BASE_URL, draft=draft, layout=layout, lang=ctx.lang)
    audit(db, ctx, "production.labels_pdf", "production_job", str(j.id),
          {"layout": layout, "labels": len(data), "offset": offset, "total": total, "draft": draft})
    db.commit()
    r = _attach(pdf, "application/pdf", f"{_safe(j.number)}-tarrat-{layout}.pdf", j.version)
    r.headers.update({"X-Total-Count": str(total), "X-Labels-Offset": str(offset), "X-Labels-Count": str(len(data))})
    return r


@router.get("/jobs/{job_id}/assembly-instructions.pdf")
def assembly_pdf(job_id: str,
                 lang: Optional[Literal["fi", "sv", "en", "de"]] = Query(None, description="Dokumentin kieli (oletus: käyttäjän kieli, vaihe 5)"),
                 ctx: Ctx = Depends(require_production_staff), db: Session = Depends(get_db)):
    """Kokoonpano-ohje: asennusjärjestys kerroksittain ja hirsikerroittain (hirsinumerot, seinät, kerrat). Leima: LUONNOS – ei valmistukseen."""
    j = prod.load_job(db, ctx, job_id)
    p = db.get(Project, j.project_id)
    spec, _ = prod.job_logs(db, j)
    pdf = ppdf.assembly_pdf(project_name=p.name, version=j.version, status=spec.status.value, job_number=j.number,
                            sequence=lg.assembly_data(db, j), draft=j.status not in ("released", "in_progress", "completed"),
                            lang=ctx.lang)
    return _attach(pdf, "application/pdf", f"{_safe(j.number)}-kokoonpano.pdf", j.version)


@router.get("/jobs/{job_id}/assembly")
def assembly_json(job_id: str, ctx: Ctx = Depends(require_production_staff), db: Session = Depends(get_db)):
    j = prod.load_job(db, ctx, job_id)
    return {"stamp": prod.DRAFT_STAMP, "job_number": j.number, "version": j.version, "sequence": lg.assembly_data(db, j)}


EXPORT_KINDS = {"cutting.csv": "text/csv; charset=utf-8", "machining.csv": "text/csv; charset=utf-8",
                "packing.csv": "text/csv; charset=utf-8", "cutting.json": "application/json",
                "machining.json": "application/json"}


@router.get("/jobs/{job_id}/export/{kind}")
def export(job_id: str, kind: str, ctx: Ctx = Depends(require_production_staff), db: Session = Depends(get_db)):
    """Katkaisu-/työstö-/pakkauslistat CSV/JSON-LUONNOKSINA (stamp "LUONNOS – ei valmistukseen" joka rivillä/kentässä).
    EI valmistustiedostoja: BTLx/DXF/STEP/IFC ovat jatkotyötä (ks. POST …/manufacturing-files)."""
    if kind not in EXPORT_KINDS:
        raise not_found("Vientimuotoa")
    j = prod.load_job(db, ctx, job_id)
    _, model = prod.job_logs(db, j)
    meta = {"number": j.number, "status": j.status, "version": j.version, "spec_hash": j.spec_hash}
    if kind.startswith("cutting"):
        plan = j.cutting_plan or inv.compute_plan(db, ctx, j, None, False)
        numbers = {l.id: l.number for l in model.logs}
        body = pcsv.cutting_csv(plan, numbers) if kind.endswith("csv") else pcsv.cutting_json(plan, numbers, meta)
    elif kind.startswith("machining"):
        body = pcsv.machining_csv(model) if kind.endswith("csv") else pcsv.machining_json(model, meta)
    else:
        if j.packing_plan is None:
            raise ApiError(404, "NOT_FOUND", "Pakkaussuunnitelmaa ei ole vielä luotu.")
        body = pcsv.packing_csv(j.packing_plan)
    audit(db, ctx, "production.export", "production_job", str(j.id), {"kind": kind, "draft": True})
    db.commit()
    return _attach(body, EXPORT_KINDS[kind], f"{_safe(j.number)}-{kind.replace('.', '-luonnos.')}", j.version)
