"""Pakkaus ja logistiikka (vaihe 4): pakkauslista (nipuet), kuormasuunnittelu ja kytkentä vaiheen 3 toimituksiin.

Painot puuttuvat, kunnes profiilin tiheys on vahvistettu (OQ-V-004) → suunnitelma on `draft` eikä painorajaa voi tarkistaa.
Kuorman rajat (pituus, paino, tilavuus) ovat konfiguroitavia: pyynnössä tai oletuksena asetuksista (ESIMERKKIARVOT).
"""
from __future__ import annotations

from typing import Any, Optional

from logengine.production import LoadLimits, assembly_sequence, plan_bundles, plan_loads
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..auth import Ctx
from ..config import get_settings
from ..db.models import Order, ProductionJob, ProductionLoad, Project
from ..errors import ApiError
from . import production as prod
from . import sales as ss
from .audit import audit


def generate_packing(db: Session, ctx: Ctx, job: ProductionJob, max_logs: int, max_volume: Optional[float],
                     max_weight: Optional[float]) -> dict[str, Any]:
    if job.status == "cancelled":
        raise prod.invalid("packing_plan", job.status, ("draft", "released", "in_progress", "on_hold", "completed"))
    if db.scalar(select(ProductionLoad.id).where(ProductionLoad.job_id == job.id, ProductionLoad.shipment_id.is_not(None))):
        raise ApiError(409, "LOADS_LINKED", "Kuormat on jo kytketty toimituksiin; pakkaussuunnitelmaa ei voi muuttaa.")
    _, model = prod.job_logs(db, job)
    plan = plan_bundles(model.logs, max_logs_per_bundle=max_logs, max_bundle_volume_m3=max_volume,
                        max_bundle_weight_kg=max_weight)
    job.packing_plan = {"plan": plan.model_dump(mode="json"),
                        "params": {"max_logs_per_bundle": max_logs, "max_bundle_volume_m3": max_volume,
                                   "max_bundle_weight_kg": max_weight}, "draft": plan.draft}
    for ld in db.scalars(select(ProductionLoad).where(ProductionLoad.job_id == job.id)):
        db.delete(ld)               # vanhat kuormat eivät enää vastaa nippuja
    job.updated_at = prod.now()
    prod.job_event(db, ctx, job, "logistics", "packing_plan", data={"bundles": len(plan.bundles), "draft": plan.draft})
    audit(db, ctx, "production.packing_plan", "production_job", str(job.id), {"bundles": len(plan.bundles)})
    return packing_json(job)


def packing_json(job: ProductionJob) -> dict[str, Any]:
    if job.packing_plan is None:
        raise ApiError(404, "NOT_FOUND", "Pakkaussuunnitelmaa ei ole vielä luotu.")
    p = job.packing_plan
    return {**p["plan"], "params": p["params"], "stamp": prod.DRAFT_STAMP if p["draft"] or job.status in ("draft", "on_hold") else None,
            "weight_note": "Paino puuttuu (tiheys null, OQ-V-004): pakkauslista on luonnos." if p["draft"] else None}


def load_json(l: ProductionLoad) -> dict[str, Any]:
    return {"id": str(l.id), "load_no": l.load_no, "bundle_numbers": l.bundle_numbers, "logs_count": l.logs_count,
            "max_length_mm": prod.num(l.max_length_mm), "volume_m3": prod.num(l.volume_m3),
            "weight_kg": prod.num(l.weight_kg), "over_limit": l.over_limit,
            "shipment_id": str(l.shipment_id) if l.shipment_id else None}


def generate_loads(db: Session, ctx: Ctx, job: ProductionJob, req: dict[str, Optional[float]]) -> dict[str, Any]:
    if job.packing_plan is None:
        generate_packing(db, ctx, job, 20, None, None)
    if db.scalar(select(ProductionLoad.id).where(ProductionLoad.job_id == job.id, ProductionLoad.shipment_id.is_not(None))):
        raise ApiError(409, "LOADS_LINKED", "Kuormat on jo kytketty toimituksiin.")
    s = get_settings()
    given = {k: v for k, v in req.items() if v is not None}
    limits = LoadLimits(max_length_mm=given.get("max_length_mm", s.LOAD_MAX_LENGTH_MM),
                        max_weight_kg=given.get("max_weight_kg", s.LOAD_MAX_WEIGHT_KG),
                        max_volume_m3=given.get("max_volume_m3", s.LOAD_MAX_VOLUME_M3))
    source = "request" if len(given) == 3 else ("mixed" if given else "default_example")
    from logengine.production import PackingPlan
    plan = PackingPlan.model_validate(job.packing_plan["plan"])
    loads, notes = plan_loads(plan, limits)
    for ld in db.scalars(select(ProductionLoad).where(ProductionLoad.job_id == job.id)):
        db.delete(ld)
    db.flush()
    for l in loads:
        db.add(ProductionLoad(organization_id=ctx.org_id, job_id=job.id, load_no=l.load_no, bundle_numbers=l.bundle_numbers,
                              logs_count=l.logs_count, max_length_mm=l.max_length_mm, volume_m3=l.volume_m3,
                              weight_kg=l.weight_kg, over_limit=l.over_limit, limits=limits.model_dump()))
    db.flush()
    prod.job_event(db, ctx, job, "logistics", "load_plan", data={"loads": len(loads), "limits_source": source})
    audit(db, ctx, "production.load_plan", "production_job", str(job.id),
          {"loads": len(loads), "limits": limits.model_dump(), "limits_source": source})
    return loads_json(db, job, notes, limits.model_dump(), source)


def loads_json(db: Session, job: ProductionJob, notes: Optional[list[str]] = None, limits: Optional[dict] = None,
               source: Optional[str] = None) -> dict[str, Any]:
    rows = list(db.scalars(select(ProductionLoad).where(ProductionLoad.job_id == job.id).order_by(ProductionLoad.load_no)))
    if rows and limits is None:
        limits = rows[0].limits
    draft = any(r.weight_kg is None for r in rows)
    return {"loads": [load_json(r) for r in rows], "limits": limits, "limits_source": source, "draft": draft,
            "stamp": prod.DRAFT_STAMP if draft else None,
            "notes": notes if notes is not None else (["Painoraja tarkistamatta: paino puuttuu (OQ-V-004)."] if draft else [])}


def link_shipments(db: Session, ctx: Ctx, job: ProductionJob) -> list[dict[str, Any]]:
    """Luo kustakin kuormasta vaiheen 3 toimituksen (planned). Toimitus ei lähde mihinkään: lähetys on erillinen toimenpide.
    BUG-042: toimitukset näkyvät asiakkaalle, joten työn on oltava vapautettu/käynnissä/valmis (ei luonnos/peruttu/pysäytetty)
    eikä suunnitelma saa olla muuttunut."""
    if job.status not in ("released", "in_progress", "completed"):
        raise prod.invalid("link_shipments", job.status, ("released", "in_progress", "completed"))
    from . import projects as psvc
    if job.status != "completed" and psvc.version_row(db, db.get(Project, job.project_id)).spec_hash != job.spec_hash:
        raise ApiError(409, "STALE", "Suunnitelma on muuttunut työn vapautuksen jälkeen; työ on pysäytettävä.")
    rows = list(db.scalars(select(ProductionLoad).where(ProductionLoad.job_id == job.id).order_by(ProductionLoad.load_no)
                           .with_for_update().execution_options(populate_existing=True)))
    if not rows:
        raise ApiError(409, "NO_LOAD_PLAN", "Kuormasuunnitelmaa ei ole: luo se ensin.")
    if any(r.over_limit for r in rows):
        raise ApiError(409, "LOAD_OVER_LIMIT", "Kuormasuunnitelmassa on rajan ylittäviä kuormia: korjaa ne ensin.")
    order = db.scalar(select(Order).where(Order.id == job.order_id).with_for_update().execution_options(populate_existing=True))
    out = []
    for r in rows:
        if r.shipment_id is None:
            sh = ss.create_shipment(db, ctx, order, None, None, f"Kuorma {r.load_no}/{len(rows)}")
            r.shipment_id = sh.id
        out.append(load_json(r))
    prod.job_event(db, ctx, job, "logistics", "link_shipments", data={"loads": len(rows)})
    audit(db, ctx, "production.link_shipments", "production_job", str(job.id), {"loads": len(rows)})
    return out


def assembly_data(db: Session, job: ProductionJob) -> list[dict[str, Any]]:
    _, model = prod.job_logs(db, job)
    return assembly_sequence(model.logs)
