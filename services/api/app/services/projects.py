"""Projektit, versiot ja työkaluputki (sama käyttöliittymälle ja AI:lle).

Jokainen muokkaava työkalukutsu: argumenttien validointi → logengine.ops.apply_tool → uusi ProjectVersion +
ToolEvent + AuditLog samassa transaktiossa. Undo/redo luovat uuden version, joka osoittaa takaisin
(ToolEvent.target_event_id); uusi muutos tyhjentää redo-pinon.
"""
from __future__ import annotations

from decimal import Decimal

import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from logengine import fixtures, ops
from logengine.model import BuildingSpec, Floor, GeneratedModel, Severity
from logengine.ops import TOOLS, ToolError, apply_tool, blocked_error, validate_args
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from ..auth import Ctx
from ..db.models import Project, ProjectVersion, PurchaseOrder, Quotation, ToolEvent
from ..errors import ApiError, not_found
from . import engine as eng
from .audit import audit
from .purchasing import purchase_order_data

TEMPLATES = ("test_building", "empty")
KEEP_AUDIT_CODES = ("PRODUCTION_BLOCKED", "NOT_IN_MVP")


# ------------------------------------------------------------------ haku ja oikeudet

def get_project(db: Session, ctx: Ctx, project_id: str, *, for_update: bool = False) -> Project:
    """Projekti kutsujan organisaatiosta; muuten 404 (ei paljasteta olemassaoloa)."""
    try:
        pid = uuid.UUID(str(project_id))
    except ValueError:
        raise not_found("Projektia") from None
    q = select(Project).where(Project.id == pid, Project.organization_id == ctx.org_id)
    if for_update:
        q = q.with_for_update().execution_options(populate_existing=True)
    p = db.scalar(q)
    if p is None:
        raise not_found("Projektia")
    return p


def version_row(db: Session, project: Project, version: Optional[int] = None) -> ProjectVersion:
    v = project.current_version if version is None else version
    pv = db.scalar(select(ProjectVersion).where(ProjectVersion.project_id == project.id, ProjectVersion.version == v))
    if pv is None:
        raise not_found(f"Versiota {v}")
    return pv


def spec_of(pv: ProjectVersion) -> BuildingSpec:
    return BuildingSpec.model_validate(pv.spec)


def project_json(p: Project, status: Optional[str] = None) -> dict[str, Any]:
    return {"id": str(p.id), "name": p.name, "manufacturer": p.manufacturer, "status": status,
            "current_version": p.current_version, "customer_id": str(p.customer_id) if p.customer_id else None,
            "country": p.country,
            "created_at": p.created_at.isoformat() if p.created_at else None,
            "updated_at": p.updated_at.isoformat() if p.updated_at else None}


def undo_redo_state(db: Session, project: Project) -> dict[str, bool]:
    can_undo = db.scalar(select(func.count()).select_from(ToolEvent).where(
        ToolEvent.project_id == project.id, ToolEvent.kind == "mutate", ToolEvent.undone.is_(False),
        ToolEvent.version_after.is_not(None), ToolEvent.version_after != ToolEvent.version_before)) > 0
    can_redo = db.scalar(select(func.count()).select_from(ToolEvent).where(
        ToolEvent.project_id == project.id, ToolEvent.redoable.is_(True))) > 0
    return {"can_undo": can_undo, "can_redo": can_redo}


# ------------------------------------------------------------------ luonti

def _new_version(db: Session, ctx: Ctx, project: Project, spec: BuildingSpec, event: Optional[ToolEvent]) -> ProjectVersion:
    pv = ProjectVersion(project_id=project.id, version=project.current_version if event is None else
                        project.current_version + 1, spec=spec.model_dump(mode="json"), spec_hash=eng.hash_of(spec),
                        status=spec.status.value, event_id=event.id if event else None, created_by=ctx.user_id)
    db.add(pv)
    project.current_version = pv.version
    project.updated_at = datetime.now(timezone.utc)
    if event is not None:
        mark_drafts_stale(db, project, pv.version, pv.spec_hash)
    return pv


def mark_drafts_stale(db: Session, project: Project, current_version: int, spec_hash: Optional[str] = None) -> None:
    """Suunnitelman muutos mitätöi aiemmista versioista tehdyt avoimet luonnokset (CLAUDE.md §14, BUG-008):
    draft-tilaiset tilausluonnokset → stale. Tarjoukset eivät ole enää tässä: tarjous vanhenee vain, jos
    spec_hash muuttuu (BUG-020); tila lasketaan lukiessa lennossa (quotations.current_hash) ja tallennetaan
    kirjoittavassa pyynnössä (_ensure_current). Hyväksytty/hylätty tarjous säilyy ennallaan."""
    db.execute(update(PurchaseOrder).where(PurchaseOrder.project_id == project.id, PurchaseOrder.status == "draft",
                                           PurchaseOrder.version < current_version).values(status="stale"))
    # Vaihe 4 (§14): muutos mitätöi hyväksynnät ja validoinnit; vapautetut työt pysäytetään (on_hold).
    from . import production as prod
    prod.on_spec_changed(db, project, current_version, spec_hash)


def create_project(db: Session, ctx: Ctx, name: str, template: str = "test_building",
                   customer_id: Optional[uuid.UUID] = None) -> tuple[Project, ProjectVersion]:
    if template not in TEMPLATES:
        raise ApiError(422, "VALIDATION_ERROR", f"Tuntematon pohja '{template}' (sallitut: {', '.join(TEMPLATES)}).")
    p = Project(id=uuid.uuid4(), organization_id=ctx.org_id, name=name, customer_id=customer_id,
                created_by=ctx.user_id, current_version=1)
    if template == "test_building":
        spec = fixtures.test_building().model_copy(update={"id": str(p.id), "name": name})
    else:
        spec = BuildingSpec(id=str(p.id), name=name, floors=[Floor(id="F0")])
    p.manufacturer = spec.manufacturer
    db.add(p)
    db.flush()
    ev = ToolEvent(project_id=p.id, organization_id=ctx.org_id, user_id=ctx.user_id, tool="create_project",
                   kind="create", source="ui", args={"name": name, "template": template},
                   result_summary=f"Projekti luotiin pohjasta {template}.", changed_paths=[], version_before=None,
                   version_after=1)
    db.add(ev)
    db.flush()
    pv = ProjectVersion(project_id=p.id, version=1, spec=spec.model_dump(mode="json"), spec_hash=eng.hash_of(spec),
                        status=spec.status.value, event_id=ev.id, created_by=ctx.user_id)
    db.add(pv)
    audit(db, ctx, "project.create", "project", str(p.id), {"template": template, "name": name})
    db.flush()
    return p, pv


# ------------------------------------------------------------------ tulokset

def issues_json(model: GeneratedModel) -> list[dict]:
    return [i.model_dump(mode="json") for i in model.issues]


def state_json(db: Session, project: Project, spec: BuildingSpec, model: GeneratedModel) -> dict[str, Any]:
    return {"version": project.current_version, "spec": spec.model_dump(mode="json"),
            "model": model.model_dump(mode="json"), "issues": issues_json(model), **undo_redo_state(db, project)}


def _event(db: Session, ctx: Ctx, project: Project, **kw) -> ToolEvent:
    ev = ToolEvent(project_id=project.id, organization_id=ctx.org_id, user_id=ctx.user_id, **kw)
    db.add(ev)
    db.flush()
    return ev


# ------------------------------------------------------------------ työkaluputki

def run_tool(db: Session, ctx: Ctx, project_id: str, name: str, raw_args: Optional[dict], *,
             source: str = "ui") -> dict[str, Any]:
    """Validoi ja suorittaa työkalun. Palauttaa {event_id, version, spec, model, issues, summary,
    changed_paths, result?}. Nostaa ToolErrorin (HTTP-koodi app/errors.py)."""
    if name not in TOOLS:
        raise ToolError("UNKNOWN_TOOL", f"Tuntematon työkalu: {name}.")
    if raw_args is not None and not isinstance(raw_args, dict):
        raise ToolError("VALIDATION_ERROR", "Argumenttien on oltava JSON-objekti.")
    args = dict(raw_args or {})
    confirm = args.pop("confirm_locked", False)
    if not isinstance(confirm, bool):
        raise ToolError("VALIDATION_ERROR", "confirm_locked on totuusarvo.")
    confirm_replace = args.pop("confirm_replace", False)
    if not isinstance(confirm_replace, bool):
        raise ToolError("VALIDATION_ERROR", "confirm_replace on totuusarvo.")
    if source == "ai":
        confirm = False   # AI ei koskaan vahvista lukitun muutoksen
        confirm_replace = False   # eikä olemassa olevan suunnitelman korvaamista pohjamallilla
    td = TOOLS[name]
    if name == "generate_quotation" and not ctx.can_see_internal:
        bad = sorted(k for k in ("margin_pct", "internal_notes") if k in args)
        if bad:
            raise ApiError(403, "FORBIDDEN", f"Kenttiä {', '.join(bad)} voi asettaa vain valmistajaorganisaation "
                                             "omistaja tai suunnittelija.")
    # Oikeus/olemassaolo ensin (404 ennen 422:ta, BUGS OBS-3); projektirivi lukitaan transaktion ajaksi.
    project = get_project(db, ctx, project_id, for_update=True)
    parsed = validate_args(name, args)

    pv = version_row(db, project)
    spec = spec_of(pv)

    if td.kind == "blocked":
        model = eng.model_for(spec)
        err = blocked_error(name, model.production_blocked)
        # Kirjataan kieltäytyminen; kutsuja vahvistaa (commit) ennen virheen välittämistä (ks. KEEP_AUDIT_CODES).
        audit(db, ctx, f"tool.refused.{name}", "project", str(project.id), {"code": err.code, "source": source})
        db.flush()
        raise err

    if name == "create_from_template" and not confirm_replace and not spec_is_empty(spec):
        # Pohjamalli korvaa koko suunnitelman: vain tyhjään suunnitelmaan ilman vahvistusta (docs/AI_AGENTS.md).
        raise ToolError("CONFIRM_REQUIRED", "Suunnitelmassa on jo rakennus. Pohjamalli korvaisi sen: luo uusi projekti "
                                            "pohjamallista (POST /api/projects) tai vahvista korvaus käyttöliittymässä "
                                            "(confirm_replace: true). Muutoksen voi kumota.")

    if td.kind == "mutate":
        tool_args = args
        if name == "add_site_building" and args.get("linked_project_id"):
            tool_args = linked_building_args(db, ctx, project, args)
        out = apply_tool(spec, name, tool_args, confirm_locked=confirm, library=eng.library(spec.manufacturer),
                         country=project.country or ctx.org.country)   # lumikuorman kansallinen arvojoukko
        model = eng.model_for(out.spec)
        if not out.changed_paths:
            ev = _event(db, ctx, project, tool=name, kind="mutate", source=source, args=args,
                        result_summary=out.summary, changed_paths=[], version_before=pv.version,
                        version_after=pv.version)
        else:
            db.execute(update(ToolEvent).where(ToolEvent.project_id == project.id, ToolEvent.redoable.is_(True))
                       .values(redoable=False))
            ev = _event(db, ctx, project, tool=name, kind="mutate", source=source,
                        args={**args, **({"confirm_locked": True} if confirm else {})}, result_summary=out.summary,
                        changed_paths=out.changed_paths, version_before=pv.version, version_after=pv.version + 1)
            _new_version(db, ctx, project, out.spec, ev)
            audit(db, ctx, f"tool.{name}", "project", str(project.id),
                  {"event_id": str(ev.id), "source": source, "version": project.current_version,
                   "confirm_locked": confirm, "changed_paths": out.changed_paths[:50]})
        db.flush()
        return {"event_id": str(ev.id), "summary": out.summary, "changed_paths": out.changed_paths,
                **state_json(db, project, out.spec, model)}

    # laskentatyökalu: ei uutta versiota
    model = eng.model_for(spec)
    summary, result = _compute(db, ctx, project, pv, spec, model, name, parsed, source=source)
    ev = _event(db, ctx, project, tool=name, kind="compute", source=source, args=args, result_summary=summary,
                changed_paths=[], version_before=pv.version, version_after=pv.version)
    audit(db, ctx, f"tool.{name}", "project", str(project.id), {"event_id": str(ev.id), "source": source})
    db.flush()
    return {"event_id": str(ev.id), "summary": summary, "changed_paths": [], "result": result,
            **state_json(db, project, spec, model)}


def linked_building_args(db: Session, ctx: Ctx, project: Project, args: dict) -> dict:
    """add_site_building + linked_project_id (schema 1.5): toisen saman organisaation projektin ulkoseinien
    ääriviiva ja korkeus kopioidaan tilannekuvana argumentteihin (deterministinen: speksiin tallentuu ääriviiva, ei
    viittausta toisen projektin elävään tilaan). Toisen organisaation projekti → 404 kuten muuallakin."""
    from logengine.geometry.site import building_height, building_outline
    lid = str(args.get("linked_project_id"))
    if lid == str(project.id):
        raise ToolError("VALIDATION_ERROR", "Projektia ei voi linkittää omalle tontilleen muuksi rakennukseksi.")
    other = get_project(db, ctx, lid)
    ospec = spec_of(version_row(db, other))
    lib = eng.library(ospec.manufacturer)
    outline, _approx = building_outline(ospec, lib)
    if outline is None:
        raise ToolError("VALIDATION_ERROR", f"Projektissa {other.name} ei ole seiniä; ääriviivaa ei voi kopioida.")
    if any(k in args for k in ("outline", "width_mm", "depth_mm")):
        raise ToolError("VALIDATION_ERROR", "Linkitetyn projektin ääriviiva kopioidaan; älä anna outline- tai "
                                            "width_mm/depth_mm-arvoja.")
    m = eng.model_for(ospec)
    x0 = min(p[0] for p in outline)
    y0 = min(p[1] for p in outline)
    out = {**args, "linked_project_id": str(other.id),
           "outline": [{"x": round(p[0] - x0, 1), "y": round(p[1] - y0, 1)} for p in outline]}
    if args.get("height_mm") is None:
        h = building_height(m.roof, [w.top_z_mm for w in m.walls])
        if h is not None:
            out["height_mm"] = h
    return out


INTERNAL_ARG_KEYS = ("internal_notes", "margin_pct", "vat_pct", "manual_lines", "line_margins")
_INTERNAL_SUMMARY = {"calculate_costs": "Kustannukset laskettu.", "generate_quotation": "Tarjousluonnos luotu."}


def redact_args(ctx: Ctx, args: Any) -> Any:
    """Luottamusraja (P1): sisäiset argumentit pois tapahtumalokista ei-sisäiseltä lukijalta."""
    if ctx.can_see_internal or not isinstance(args, dict):
        return args
    return {k: v for k, v in args.items() if k not in INTERNAL_ARG_KEYS}


def redact_summary(ctx: Ctx, tool: Optional[str], summary: Optional[str]) -> Optional[str]:
    """Kustannus- ja tarjoustyökalujen yhteenveto voi sisältää sisäisen kustannuksen tai luonnoshinnan."""
    if ctx.can_see_internal or tool not in _INTERNAL_SUMMARY:
        return summary
    return _INTERNAL_SUMMARY[tool]


def _materials_summary(m: dict) -> dict[str, Any]:
    p = m["cutting_plan"]
    return {"bars": len(p["bars"]), "baseline_bars": p["baseline_bars"],
            "purchased_volume_m3": p["purchased_volume_m3"], "nominal_volume_m3": p["nominal_volume_m3"],
            "actual_volume_m3": p["actual_volume_m3"], "waste_volume_m3": p["waste_volume_m3"],
            "reusable_offcut_volume_m3": p["reusable_offcut_volume_m3"], "savings_eur": p["savings_eur"],
            "savings_pct": p["savings_pct"], "material_balance": m["material_balance"],
            "issues": p["issues"], "prices_are_examples": m["pricing"]["is_example"]}


def _costs_summary(c: Optional[dict], internal: bool = True) -> Optional[dict]:
    if c is None:
        return None
    if not internal:      # luottamusraja (P1): vain asiakashinta
        return {k: c[k] for k in ("vat_pct", "customer_total_excl_vat_eur", "customer_total_incl_vat_eur",
                                  "contains_example_prices")}
    return {k: c[k] for k in ("internal_total_eur", "margin_pct", "vat_pct", "customer_total_excl_vat_eur",
                              "customer_total_incl_vat_eur", "contains_example_prices")} | {
        "lines": [{"category": l["category"], "description": l["description"], "quantity": l["quantity"],
                   "unit": l["unit"], "total_eur": l["total_eur"], "is_example_price": l["is_example_price"]}
                  for l in c["internal_lines"]]}


def _insert_numbered(db: Session, ctx: Ctx, model_cls, prefix: str, make) -> Any:
    """Lisää numeroidun rivin (TAR-/TIL-vvvv-nnnn). Rinnakkainen pyyntö voi varata saman numeron → uniikkirikko;
    yritetään savepointilla uudelleen seuraavalla numerolla (BUGS OBS-4)."""
    from sqlalchemy.exc import IntegrityError
    for attempt in range(5):
        number = _next_number(db, ctx, model_cls, prefix)
        obj = make(number)
        sp = db.begin_nested()
        try:
            db.add(obj)
            db.flush()
            sp.commit()
            return obj
        except IntegrityError:
            sp.rollback()
            if attempt == 4:
                raise ApiError(409, "CONFLICT", "Numerointi epäonnistui rinnakkaisen pyynnön takia; yritä uudelleen.") from None
    raise AssertionError("unreachable")  # pragma: no cover


def _next_number(db: Session, ctx: Ctx, model_cls, prefix: str) -> str:
    year = datetime.now(timezone.utc).year
    n = db.scalar(select(func.count()).select_from(model_cls).where(model_cls.organization_id == ctx.org_id)) + 1
    while db.scalar(select(model_cls.id).where(model_cls.organization_id == ctx.org_id,
                                                model_cls.number == f"{prefix}-{year}-{n:04d}")):
        n += 1
    return f"{prefix}-{year}-{n:04d}"


def spec_is_empty(spec: BuildingSpec) -> bool:
    """Ei seiniä, aukkoja, huoneita, kalusteita eikä terasseja: pohjamallin voi ladata ilman vahvistusta."""
    return not spec.terraces and all(not (f.walls or f.openings or f.rooms or f.fixtures) for f in spec.floors)


def _compute(db: Session, ctx: Ctx, project: Project, pv: ProjectVersion, spec: BuildingSpec,
             model: GeneratedModel, name: str, a, *, source: str = "ui") -> tuple[str, dict[str, Any]]:
    base = f"/api/projects/{project.id}"
    if name == "list_components":
        res = ops.run_list_components(a.model_dump(), eng.library(spec.manufacturer))
        extra = " (lista lyhennetty)" if res["truncated"] else ""
        cat = res["catalog"] or {}
        ver = f", kirjasto {cat.get('catalog_version')}" if cat.get("catalog_version") else ""
        return f"Komponenttihaku {res['category']}: {res['total']} osumaa{extra}{ver}.", res
    if name == "list_templates":
        res = ops.run_list_templates(a.model_dump())
        return f"Pohjamalleja {len(res.get('items', []))} kpl.", res
    sev = {s.value: sum(1 for i in model.issues if i.severity == s) for s in Severity}
    if name in ("regenerate_geometry", "generate_logs"):
        vol = sum(l.volume_m3 for l in model.logs)
        res = {"logs": len(model.logs), "joints": len(model.joints), "nominal_volume_m3": round(vol, 6),
               "walls": [w.model_dump(mode="json") for w in model.walls], "production_blocked": model.production_blocked,
               "spec_hash": model.spec_hash}
        if name == "generate_logs":
            res["log_list_csv"] = f"{base}/export/logs.csv"
        return (f"Malli generoitu: {len(model.logs)} hirttä, {len(model.joints)} liitosta, "
                f"{vol:.3f} m³ nimellistä tilavuutta."), res
    if name == "validate_design":
        return (f"Tarkistus: {sev['error']} virhettä, {sev['warning']} varoitusta, "
                f"{sev['blocks_production']} tuotannon estävää. Tuotanto {'estetty' if model.production_blocked else 'sallittu'}."), \
            {"issue_counts": sev, "production_blocked": model.production_blocked, "issues": issues_json(model)}
    price = eng.pricing(db, ctx.org_id, spec.manufacturer, project.country or ctx.org.country)
    if name in ("calculate_materials", "optimize_raw_material"):
        m = eng.materials_for(spec, model, price, params=eng.cutting_params(a.model_dump()))
        s = _materials_summary(m)
        txt = (f"Aihioita {s['bars']} kpl (naiivi {s['baseline_bars']}), ostettava {s['purchased_volume_m3']:.3f} m³, "
               f"valmis {s['nominal_volume_m3']:.3f} m³, hukka {s['waste_volume_m3']:.3f} m³.")
        if name == "optimize_raw_material" and s["savings_eur"] is not None:
            txt += f" Säästö {s['savings_eur']:.0f} € ({s['savings_pct']:.1f} %), ESIMERKKIHINNOIN."
        return txt, s
    if name == "calculate_costs":
        m = eng.materials_for(spec, model, price, extras=a.extras)
        if m["costs"] is None:
            raise ToolError("VALIDATION_ERROR", m["cost_error"] or "Kustannuksia ei voitu laskea.")
        c = _costs_summary(m["costs"], internal=ctx.can_see_internal)
        flag = " (ESIMERKKIHINTOJA)" if c["contains_example_prices"] else ""
        if not ctx.can_see_internal:
            return (f"Asiakashinta {c['customer_total_incl_vat_eur']:.0f} € sis. ALV{flag}."), c
        return (f"Sisäinen kustannus {c['internal_total_eur']:.0f} €, asiakashinta "
                f"{c['customer_total_incl_vat_eur']:.0f} € sis. ALV{flag}."), c
    if name == "generate_quotation":
        from . import quotations as qsvc
        q = qsvc.create_quotation(db, ctx, project, pv, spec, model, customer_name=a.customer_name, notes=a.notes,
                                  valid_days=a.valid_days, terms=a.terms, internal_notes=a.internal_notes,
                                  margin_pct=None if a.margin_pct is None else Decimal(str(a.margin_pct)),
                                  vat_pct=None if a.vat_pct is None else Decimal(str(a.vat_pct)),
                                  ai_authored_fields=[f for f in ("customer_name", "notes", "terms")
                                                      if source == "ai" and getattr(a, f, None)])
        number, d = q.number, q.data
        t = d["totals"]
        incl = t["gross_cents"] / 100
        return (f"Tarjousluonnos {number} luotu: {incl:.0f} € sis. ALV"
                f"{' (ESIMERKKIHINTOJA)' if q.contains_example_prices else ''}. Ei lähetetty."), \
            {"quotation_id": str(q.id), "number": number, "status": "draft", "valid_until": d["valid_until"],
             "total_excl_vat_eur": t["net_cents"] / 100, "total_incl_vat_eur": incl,
             "contains_example_prices": q.contains_example_prices}
    if name == "generate_drawings":
        docs = [{"kind": k, "url": f"{base}/export/{k}"} for k in ("report.pdf", "logs.csv", "cutting.csv",
                                                                   "model.json")]
        return "Piirustukset ja raportti ovat ladattavissa (PDF, CSV, JSON).", {"documents": docs,
                                                                               "version": pv.version}
    if name == "create_purchase_order_draft":
        m = eng.materials_for(spec, model, price)
        data = purchase_order_data(spec, model, m["cutting_plan"], eng.library(spec.manufacturer))
        data.update({"delivery_address": a.delivery_address, "requested_delivery_date": a.requested_delivery_date,
                     "notes": a.notes})
        po = _insert_numbered(db, ctx, PurchaseOrder, "TIL", lambda number: PurchaseOrder(
            organization_id=ctx.org_id, project_id=project.id, version=pv.version, number=number,
            supplier=data["supplier"]["id"], status="draft", data=data,
            total_volume_m3=round(data["total_purchased_volume_m3"], 4), created_by=ctx.user_id))
        number = po.number
        return (f"Tilausluonnos {number} luotu ({data['total_purchased_volume_m3']:.3f} m³ aihioita). "
                "LUONNOS – ei lähetetty valmistajalle."), \
            {"purchase_order_id": str(po.id), "number": number, "status": "draft", "sent": False,
             "lines": data["raw_lines"], "total_purchased_volume_m3": data["total_purchased_volume_m3"],
             "pdf_url": f"{base}/export/purchase-order-draft.pdf"}
    raise ToolError("NOT_IN_MVP", f"{name} ei ole käytössä MVP-versiossa.")   # pragma: no cover


# ------------------------------------------------------------------ undo / redo

def undo(db: Session, ctx: Ctx, project_id: str) -> dict[str, Any]:
    project = get_project(db, ctx, project_id, for_update=True)
    target = db.scalar(select(ToolEvent).where(
        ToolEvent.project_id == project.id, ToolEvent.kind == "mutate", ToolEvent.undone.is_(False),
        ToolEvent.version_after != ToolEvent.version_before).order_by(ToolEvent.seq.desc()).limit(1))
    if target is None:
        raise ApiError(409, "NOTHING_TO_UNDO", "Ei kumottavaa muutosta.")
    spec = spec_of(version_row(db, project, target.version_before))
    return _restore(db, ctx, project, target, spec, "undo", f"Kumottiin: {target.result_summary}",
                    undone=True, redoable=True)


def redo(db: Session, ctx: Ctx, project_id: str) -> dict[str, Any]:
    project = get_project(db, ctx, project_id, for_update=True)
    target = db.scalar(select(ToolEvent).where(ToolEvent.project_id == project.id, ToolEvent.redoable.is_(True))
                       .order_by(ToolEvent.seq.asc()).limit(1))
    if target is None:
        raise ApiError(409, "NOTHING_TO_REDO", "Ei palautettavaa muutosta.")
    spec = spec_of(version_row(db, project, target.version_after))
    return _restore(db, ctx, project, target, spec, "redo", f"Palautettiin: {target.result_summary}",
                    undone=False, redoable=False)


def _restore(db: Session, ctx: Ctx, project: Project, target: ToolEvent, spec: BuildingSpec, kind: str,
             summary: str, *, undone: bool, redoable: bool) -> dict[str, Any]:
    before = project.current_version
    target.undone, target.redoable = undone, redoable
    ev = _event(db, ctx, project, tool=kind, kind=kind, source="ui", args={"target_event_id": str(target.id)},
                result_summary=summary, changed_paths=list(target.changed_paths or []), version_before=before,
                version_after=before + 1, target_event_id=target.id)
    _new_version(db, ctx, project, spec, ev)
    audit(db, ctx, f"project.{kind}", "project", str(project.id), {"event_id": str(ev.id),
                                                                   "target_event_id": str(target.id)})
    db.flush()
    model = eng.model_for(spec)
    return {"event_id": str(ev.id), "summary": summary, "changed_paths": ev.changed_paths,
            **state_json(db, project, spec, model)}


def restore_version(db: Session, ctx: Ctx, project_id: str, version: int) -> dict[str, Any]:
    """Palauttaa vanhan version sisällön uutena versiona (kumottavissa kuten muutkin muutokset)."""
    project = get_project(db, ctx, project_id, for_update=True)
    old = spec_of(version_row(db, project, version))
    cur_pv = version_row(db, project)
    cur = spec_of(cur_pv)
    from logengine.ops import changed_paths
    paths = changed_paths(cur, old)
    summary = f"Palautettiin versio {version}."
    if not paths:
        model = eng.model_for(cur)
        return {"event_id": None, "summary": summary + " (ei muutosta)", "changed_paths": [],
                **state_json(db, project, cur, model)}
    db.execute(update(ToolEvent).where(ToolEvent.project_id == project.id, ToolEvent.redoable.is_(True))
               .values(redoable=False))
    ev = _event(db, ctx, project, tool="restore_version", kind="mutate", source="ui", args={"version": version},
                result_summary=summary, changed_paths=paths, version_before=cur_pv.version,
                version_after=cur_pv.version + 1)
    _new_version(db, ctx, project, old, ev)
    audit(db, ctx, "project.restore_version", "project", str(project.id), {"version": version})
    db.flush()
    return {"event_id": str(ev.id), "summary": summary, "changed_paths": paths,
            **state_json(db, project, old, eng.model_for(old))}
