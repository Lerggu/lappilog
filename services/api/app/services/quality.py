"""Laadunvalvonta (vaihe 4): tarkistuslistat työvaiheittain, tarkastukset, poikkeamat, hylkäys/uusinta.

Toleranssit tulevat vain vahvistetusta valmistajan datasta (`load_tolerances`, nyt null → "toleranssi puuttuu").
Poikkeaman tilakone: open → rework | rejected → resolved. Hylkäys (`rejected`) tarkoittaa hirren uusintavalmistusta;
päätös on aina ihmisen (valmistajan owner/designer), ei automaattinen.
"""
from __future__ import annotations

from typing import Any, Optional

from logengine.production import CHECKLISTS, evaluate_inspection, load_tolerances
from logengine.production.qc import STEP_FI
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..auth import Ctx
from ..config import get_settings
from ..db.models import Project, ProductionJob, ProductionLabel, QualityDeviation, QualityInspection
from ..errors import ApiError, not_found
from . import production as prod
from .audit import audit

DEV_STATUS_FI = {"open": "avoin", "rework": "uusinta", "rejected": "hylätty (uusintavalmistus)", "resolved": "ratkaistu"}
DEV_TRANSITIONS = {"rework": (("open",), "rework"), "reject": (("open",), "rejected"),
                   "resolve": (("rework", "rejected", "open"), "resolved")}


def checklists_json() -> list[dict[str, Any]]:
    return [{"step": k, "label": STEP_FI[k], "items": v} for k, v in CHECKLISTS.items()]


def label_by_number(db: Session, job: ProductionJob, number: int) -> ProductionLabel:
    l = db.scalar(select(ProductionLabel).where(ProductionLabel.job_id == job.id, ProductionLabel.number == number))
    if l is None:
        raise not_found("Hirttä")
    return l


def inspection_json(i: QualityInspection, number: Optional[int] = None) -> dict[str, Any]:
    return {"id": str(i.id), "job_id": str(i.job_id), "step": i.step_kind, "log_number": number, "status": i.status,
            "items": i.items, "note": i.note, "created_at": prod.iso(i.created_at),
            "tolerance_missing": any(r.get("result") == "tolerance_missing" for r in i.items)}


def deviation_json(d: QualityDeviation, number: Optional[int] = None) -> dict[str, Any]:
    return {"id": str(d.id), "job_id": str(d.job_id), "step": d.step_kind, "log_number": number,
            "inspection_id": str(d.inspection_id) if d.inspection_id else None, "description": d.description,
            "severity": d.severity, "status": d.status, "status_label": DEV_STATUS_FI[d.status],
            "disposition_note": d.disposition_note, "resolution_note": d.resolution_note,
            "created_at": prod.iso(d.created_at), "updated_at": prod.iso(d.updated_at)}


def create_inspection(db: Session, ctx: Ctx, job: ProductionJob, step: str, log_number: Optional[int],
                      items: list[dict[str, Any]], note: Optional[str]) -> tuple[QualityInspection, Optional[QualityDeviation]]:
    if step not in CHECKLISTS:
        raise ApiError(422, "VALIDATION_ERROR", f"step on {' | '.join(CHECKLISTS)}.")
    if job.status not in ("released", "in_progress", "on_hold"):
        raise prod.invalid("inspect", job.status, ("released", "in_progress", "on_hold"))
    n = db.scalar(select(func.count()).select_from(QualityInspection).where(QualityInspection.job_id == job.id)) or 0
    if n >= get_settings().MAX_INSPECTIONS_PER_JOB:           # SEC-041
        raise ApiError(409, "LIMIT", f"Työllä voi olla enintään {get_settings().MAX_INSPECTIONS_PER_JOB} tarkastusta.")
    label = label_by_number(db, job, log_number) if log_number is not None else None
    tol = load_tolerances(db.get(Project, job.project_id).manufacturer)
    status, rows = evaluate_inspection(step, items, tol)
    insp = QualityInspection(organization_id=ctx.org_id, job_id=job.id, step_kind=step,
                             label_id=label.id if label else None, status=status, items=rows, note=note,
                             inspector_id=ctx.user_id)
    db.add(insp)
    db.flush()
    dev = None
    if status == "failed":
        failed = [f"{r['label']}" + (f" (poikkeama {r['deviation_mm']} mm)" if "deviation_mm" in r else "")
                  for r in rows if r["result"] == "fail"]
        dev = QualityDeviation(organization_id=ctx.org_id, job_id=job.id, step_kind=step,
                               label_id=label.id if label else None, inspection_id=insp.id, severity="major",
                               description="Tarkastus hylkäsi: " + "; ".join(failed), status="open",
                               reported_by=ctx.user_id)
        db.add(dev)
        db.flush()
    prod.job_event(db, ctx, job, "quality", "inspection", step=step,
                   data={"inspection_id": str(insp.id), "status": status, "log_number": log_number,
                         "deviation_id": str(dev.id) if dev else None})
    audit(db, ctx, "quality.inspection", "quality_inspection", str(insp.id),
          {"job": job.number, "step": step, "status": status, "log_number": log_number})
    return insp, dev


def create_deviation(db: Session, ctx: Ctx, job: ProductionJob, step: str, log_number: Optional[int], description: str,
                     severity: str) -> QualityDeviation:
    if step not in CHECKLISTS:
        raise ApiError(422, "VALIDATION_ERROR", f"step on {' | '.join(CHECKLISTS)}.")
    if job.status in ("cancelled", "completed"):
        raise prod.invalid("report_deviation", job.status, ("draft", "released", "in_progress", "on_hold"))
    n = db.scalar(select(func.count()).select_from(QualityDeviation).where(QualityDeviation.job_id == job.id)) or 0
    if n >= get_settings().MAX_DEVIATIONS_PER_JOB:             # SEC-041
        raise ApiError(409, "LIMIT", f"Työllä voi olla enintään {get_settings().MAX_DEVIATIONS_PER_JOB} poikkeamaa.")
    label = label_by_number(db, job, log_number) if log_number is not None else None
    d = QualityDeviation(organization_id=ctx.org_id, job_id=job.id, step_kind=step, label_id=label.id if label else None,
                         description=description, severity=severity, status="open", reported_by=ctx.user_id)
    db.add(d)
    db.flush()
    prod.job_event(db, ctx, job, "quality", "deviation", step=step,
                   data={"deviation_id": str(d.id), "severity": severity, "log_number": log_number})
    audit(db, ctx, "quality.deviation", "quality_deviation", str(d.id),
          {"job": job.number, "step": step, "severity": severity, "log_number": log_number})
    return d


def deviation_transition(db: Session, ctx: Ctx, deviation_id: str, action: str, note: Optional[str]) -> QualityDeviation:
    """Poikkeaman käsittely (valmistajan owner/designer): rework | reject | resolve. Päätös on aina ihmisen."""
    d = db.scalar(select(QualityDeviation).where(QualityDeviation.id == prod.uid(deviation_id, "Poikkeamaa"),
                                                 QualityDeviation.organization_id == ctx.org_id).with_for_update().execution_options(populate_existing=True))
    if d is None:
        raise not_found("Poikkeamaa")
    allowed, target = DEV_TRANSITIONS[action]
    if d.status not in allowed:
        raise prod.invalid(action, d.status, allowed)
    if note is None or len(note.strip()) < 3:
        raise ApiError(422, "VALIDATION_ERROR", "Perustelu (note, vähintään 3 merkkiä) vaaditaan.")
    before = d.status
    d.status, d.updated_at = target, prod.now()
    if action == "resolve":
        d.resolution_note, d.resolved_by = note.strip(), ctx.user_id
    else:
        d.disposition_note, d.decided_by = note.strip(), ctx.user_id
    job = db.get(ProductionJob, d.job_id)
    prod.job_event(db, ctx, job, "quality", f"deviation_{action}", frm=before, to=target, step=d.step_kind, note=note,
                   data={"deviation_id": str(d.id)})
    audit(db, ctx, f"quality.deviation.{action}", "quality_deviation", str(d.id),
          {"job": job.number, "from": before, "to": target, "note": note})
    return d


def list_inspections(db: Session, job: ProductionJob, step: Optional[str], limit: int, offset: int):
    cond = [QualityInspection.job_id == job.id]
    if step:
        cond.append(QualityInspection.step_kind == step)
    total = db.scalar(select(func.count()).select_from(QualityInspection).where(*cond)) or 0
    rows = db.execute(select(QualityInspection, ProductionLabel.number)
                      .outerjoin(ProductionLabel, ProductionLabel.id == QualityInspection.label_id).where(*cond)
                      .order_by(QualityInspection.created_at.desc(), QualityInspection.id).limit(limit).offset(offset)).all()
    return [inspection_json(i, n) for i, n in rows], total


def list_deviations(db: Session, job: ProductionJob, status: Optional[str], limit: int, offset: int):
    cond = [QualityDeviation.job_id == job.id]
    if status:
        cond.append(QualityDeviation.status == status)
    total = db.scalar(select(func.count()).select_from(QualityDeviation).where(*cond)) or 0
    rows = db.execute(select(QualityDeviation, ProductionLabel.number)
                      .outerjoin(ProductionLabel, ProductionLabel.id == QualityDeviation.label_id).where(*cond)
                      .order_by(QualityDeviation.created_at.desc(), QualityDeviation.id).limit(limit).offset(offset)).all()
    return [deviation_json(d, n) for d, n in rows], total
