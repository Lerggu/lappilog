"""Viennit: logs.csv, cutting.csv, model.json, report.pdf, purchase-order-draft.pdf, site-plan.svg, site-plan.pdf,
model.ifc (IFC4, suunnitteluvienti), permit-drawings.pdf (alustava lupapiirustussarja, A3),
wall-drawings.pdf (seinäpiirustukset/hirsikaaviot, A3) ja materials.xlsx (Excel-työkirja).
Sisältö muodostetaan aina nykyisestä versiosta; metatiedot tallennetaan documents-tauluun."""
from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timezone

from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..auth import Ctx, get_ctx
from ..db import get_db
from ..db.models import Document, PurchaseOrder
from ..errors import not_found
from ..ratelimit import heavy_compute
from ..exports.csv_export import cutting_csv, logs_csv
from ..exports import ifc as ifc_export
from ..exports.materials_xlsx import materials_xlsx
from ..exports.permit_drawings import permit_drawings_pdf
from ..exports.wall_drawings import wall_drawings_pdf
from ..exports.pdf import purchase_order_pdf, report_pdf
from ..exports.structural_brief import structural_brief_pdf
from ..exports.site_plan import site_plan_pdf, site_plan_svg
from ..services import engine as eng
from ..services import projects as svc
from ..services.audit import audit
from ..services.purchasing import purchase_order_data

router = APIRouter(prefix="/api/projects/{project_id}/export", tags=["exports"])

KINDS = {"logs.csv": "text/csv; charset=utf-8", "cutting.csv": "text/csv; charset=utf-8",
         "model.json": "application/json", "report.pdf": "application/pdf",
         "purchase-order-draft.pdf": "application/pdf",
         # schema 1.5: asemapiirros (vain kun projektilla on tontti; muuten 404)
         "site-plan.svg": "image/svg+xml; charset=utf-8", "site-plan.pdf": "application/pdf",
         # §10: suunnitteluvientejä (EI §9-valmistustiedostoja; ei vaadi tuotantovapautusta, ei hintoja). JWT-kirjautuminen
         # vaaditaan (get_ctx): upotus-/konfiguraattorisessiot eivät pääse näihin reitteihin.
         "model.ifc": "application/x-step", "permit-drawings.pdf": "application/pdf",
         # §5/§10: seinäpiirustukset (hirsinumerot = logs.csv) ja Excel-työkirja; suunnitteluvientejä, ei tuotantovapautusporttia (D-021)
         "wall-drawings.pdf": "application/pdf",
         # §14: alustavan mitoituksen kooste rakennesuunnittelijalle (vain kun kuormat on annettu; muuten 404)
         "structural-brief.pdf": "application/pdf",
         "materials.xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"}


def _safe(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9_-]+", "_", name).strip("_")[:60] or "projekti"


@router.get("/{kind}")
def export(project_id: str, kind: str,
           lang: Optional[Literal["fi", "sv", "en", "de"]] = Query(None, description="Dokumentin kieli (oletus: käyttäjän kieli, vaihe 5)"),
           detail: Literal["walls", "logs"] = Query("walls", description="model.ifc: seinät (oletus) tai yksittäiset hirret"),
           ctx: Ctx = Depends(get_ctx), db: Session = Depends(get_db)):
    if kind not in KINDS:
        raise not_found("Vientimuotoa")
    p = svc.get_project(db, ctx, project_id)
    pv = svc.version_row(db, p)
    spec = svc.spec_of(pv)
    model = eng.model_for(spec)
    lib = eng.library(spec.manufacturer)
    if kind.startswith("site-plan.") and model.site is None:
        raise not_found("Tonttia")
    if kind == "structural-brief.pdf" and (model.structure is None or model.structure.preliminary is None):
        raise not_found("Alustavaa mitoitusta")
    if kind == "logs.csv":
        body = logs_csv(model)
    elif kind == "site-plan.svg":
        body = site_plan_svg(project_name=p.name, version=pv.version, spec=spec, model=model, lang=ctx.lang,
                             date=datetime.now(timezone.utc).strftime("%Y-%m-%d"))
    elif kind == "site-plan.pdf":
        with heavy_compute():
            body = site_plan_pdf(project_name=p.name, version=pv.version, spec=spec, model=model, lang=ctx.lang)
    elif kind == "model.ifc":
        if not ifc_export.available():            # pragma: no cover - riippuvuus asennettu pyproject.tomlissa
            raise HTTPException(501, {"code": "NOT_IMPLEMENTED", "message": "IFC-vienti ei ole käytettävissä (ifcopenshell puuttuu)"})
        with heavy_compute():
            body = ifc_export.model_ifc(project_name=p.name, version=pv.version, spec=spec, model=model, lib=lib,
                                        date=datetime.now(timezone.utc).strftime("%Y-%m-%d"), detail=detail)
    elif kind == "permit-drawings.pdf":
        with heavy_compute():
            body = permit_drawings_pdf(project_name=p.name, version=pv.version, spec=spec, model=model, lib=lib,
                                       lang=ctx.lang, date=datetime.now(timezone.utc).strftime("%Y-%m-%d"))
    elif kind == "wall-drawings.pdf":
        with heavy_compute():
            body = wall_drawings_pdf(project_name=p.name, version=pv.version, spec=spec, model=model, lib=lib,
                                     lang=ctx.lang, date=datetime.now(timezone.utc).strftime("%Y-%m-%d"))
    elif kind == "structural-brief.pdf":
        with heavy_compute():
            body = structural_brief_pdf(project_name=p.name, version=pv.version, spec=spec, model=model, lib=lib)
    elif kind == "model.json":
        dump = model.model_dump(mode="json")
        if not ctx.can_see_internal:      # SEC-038: ei sisäisiä kustannuksia (cost_eur) muille kuin owner/designer
            for lg in dump.get("logs", []):
                lg.pop("cost_eur", None)
        body = json.dumps(dump, ensure_ascii=False, indent=1).encode("utf-8")
    else:
        mats = eng.materials_for(spec, model, eng.pricing(db, ctx.org_id, spec.manufacturer, p.country or ctx.org.country))
        if kind == "cutting.csv":
            body = cutting_csv(mats["cutting_plan"])
        elif kind == "materials.xlsx":
            with heavy_compute():
                # D-011/SEC-038: sisäiset kustannukset, kate ja hirsikohtainen cost_eur vain owner/designer valmistajaorganisaatiossa
                body = materials_xlsx(project_name=p.name, version=pv.version, spec=spec, model=model, lib=lib, materials=mats,
                                      internal=ctx.can_see_internal, lang=ctx.lang,
                                      date=datetime.now(timezone.utc).strftime("%Y-%m-%d"))
        elif kind == "report.pdf":
            with heavy_compute():
                # SEC-038: sisäinen kustannus/kate vain valmistajan owner/designer (Ctx.can_see_internal, D-011)
                body = report_pdf(project_name=p.name, version=pv.version, spec=spec, model=model, lib=lib,
                                  materials=mats, internal=ctx.can_see_internal, lang=ctx.lang)
        else:
            po = db.scalar(select(PurchaseOrder).where(PurchaseOrder.project_id == p.id,
                                                       PurchaseOrder.organization_id == ctx.org_id,
                                                       PurchaseOrder.version == pv.version)
                           .order_by(PurchaseOrder.created_at.desc()).limit(1))
            data = po.data if po is not None else purchase_order_data(spec, model, mats["cutting_plan"], lib)
            body = purchase_order_pdf(project_name=p.name, version=pv.version, spec=spec, data=data,
                                      number=po.number if po else None, status=po.status if po else "draft")
    base, ext = kind.rsplit(".", 1)
    filename = f"{_safe(p.name)}_v{pv.version}_{base}.{ext}"
    sha = hashlib.sha256(body).hexdigest()
    # SEC-015: sama käyttäjä + versio + muoto + sisältö kirjataan vain kerran (toistuvat lataukset eivät kasvata
    # documents- ja audit_logs-tauluja). Uusi versio, eri sisältö tai eri käyttäjä kirjataan.
    seen = db.scalar(select(Document.id).where(Document.project_id == p.id, Document.version == pv.version,
                                               Document.kind == kind, Document.sha256 == sha,
                                               Document.created_by == ctx.user_id).limit(1))
    if seen is None:
        db.add(Document(organization_id=ctx.org_id, project_id=p.id, version=pv.version, kind=kind, filename=filename,
                        content_type=KINDS[kind], size_bytes=len(body), sha256=sha, created_by=ctx.user_id))
        audit(db, ctx, "export." + kind, "project", str(p.id), {"version": pv.version, "bytes": len(body)})
        db.commit()
    return Response(content=body, media_type=KINDS[kind],
                    headers={"Content-Disposition": f'attachment; filename="{filename}"',
                             "X-Project-Version": str(pv.version), "Cache-Control": "no-store"})
