"""Teollinen valmistus (vaihe 4): koneprofiilit, hyväksynnät, validointi, tuotantotyöt, vaiheet, jonot ja skannaus.

Ks. docs/PRODUCTION.md. Keskeiset säännöt:
- Työn luonti on aina sallittu luonnoksena (`draft`), mutta VAPAUTUS (`release`) on portin takana (`release_reasons`):
  tilaus vahvistettu, malli ei production_blocked (D-013), validointi ajettu + hyväksytty (ihminen), rakennesuunnittelijan ja
  valmistusteknisen hyväksynnän statukset voimassa (§14), asiakas on hyväksynyt tarjouksen, suunnitelma ei ole muuttunut.
  Porttia ei voi ohittaa parametrilla; muutos mitätöi hyväksynnät (`on_spec_changed`).
- Konekohtaisia adaptereita ei ole (§9): koneprofiili on yleinen ja `unverified`, kunnes ihminen vahvistaa sen.
- Kaikki kirjoitukset: auditointi (`audit_logs`) + työn tapahtumaloki (`production_events`).
"""
from __future__ import annotations

import re
import secrets
import uuid
from datetime import date, datetime, timezone
from typing import Any, Optional

from logengine.production import (STEP_KINDS, MachineProfileSpec, estimate_step_minutes, load_tolerances,
                                  validate_for_production)
from logengine.production.estimate import BASIS as ESTIMATE_BASIS
from logengine.production.qc import STEP_FI
from sqlalchemy import and_, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..auth import Ctx
from ..config import get_settings
from ..db.models import (AuditLog, DesignApproval, MachineProfile, Order, Project, ProductionEvent, ProductionJob,
                         ProductionLabel, ProductionScan, ProductionStep, ProductionValidation, ProjectVersion,
                         Quotation, QualityDeviation, QualityInspection)
from ..errors import ApiError, forbidden, not_found
from . import engine as eng
from . import projects as psvc
from . import sales as ss
from .audit import audit

# ------------------------------------------------------------------ yhteiset

JOB_STATUS_FI = {"draft": "luonnos", "released": "vapautettu", "in_progress": "työn alla", "on_hold": "pysäytetty",
                 "completed": "valmis", "cancelled": "peruttu"}
STEP_STATUS_FI = {"pending": "odottaa", "in_progress": "työn alla", "done": "valmis", "skipped": "ohitettu"}
# tuotantotyön tilakone (sama muoto kuin tilauksilla): toiminto -> (sallitut lähtötilat, kohdetila)
JOB_TRANSITIONS = {"release": (("draft", "on_hold"), "released"),
                   "hold": (("released", "in_progress"), "on_hold"),
                   "complete": (("in_progress",), "completed"),
                   "cancel": (("draft", "released", "in_progress", "on_hold"), "cancelled")}
STEP_SKIPPABLE = ("planing", "machining")
# vaihe -> sallitut konelajit
STEP_MACHINE_KINDS = {"cutting": ("saw", "other"), "planing": ("planer", "other"), "machining": ("joinery_cnc", "other"),
                      "packing": ("packing", "other"), "loading": ("packing", "other"), "quality": ("other",)}
DRAFT_STAMP = "LUONNOS – ei valmistukseen"
TOKEN_RE = re.compile(r"[A-Za-z0-9_-]{8,32}")
MAX_LABELS_PER_JOB = 5000


def now() -> datetime:
    return datetime.now(timezone.utc)


def uid(v: str, what: str) -> uuid.UUID:
    try:
        return uuid.UUID(str(v))
    except ValueError:
        raise not_found(what) from None


def invalid(what: str, status: str, allowed: tuple[str, ...], code: str = "INVALID_STATE") -> ApiError:
    return ApiError(409, code, f"Toiminto '{what}' ei ole sallittu tilassa '{status}' (sallitut: {', '.join(allowed)}).",
                    details={"status": status, "allowed_from": list(allowed)})


def iso(d: Any) -> Optional[str]:
    return d.isoformat() if d is not None else None


def num(v: Any) -> Optional[float]:
    return None if v is None else float(v)


def job_event(db: Session, ctx: Optional[Ctx], job: ProductionJob, kind: str, action: str, *, frm: Optional[str] = None,
              to: Optional[str] = None, step: Optional[str] = None, note: Optional[str] = None,
              data: Optional[dict[str, Any]] = None) -> None:
    db.add(ProductionEvent(job_id=job.id, organization_id=job.organization_id, kind=kind, action=action, from_status=frm,
                           to_status=to, step_kind=step, note=note, data=data or {},
                           user_id=ctx.user_id if ctx else None))


# ------------------------------------------------------------------ koneprofiilit

def machine_json(m: MachineProfile) -> dict[str, Any]:
    return {"id": str(m.id), "name": m.name, "kind": m.kind, "max_length_mm": num(m.max_length_mm),
            "max_width_mm": num(m.max_width_mm), "max_height_mm": num(m.max_height_mm),
            "supported_operations": list(m.supported_operations or []), "status": m.status,
            "verification_source": m.verification_source, "verified_at": iso(m.verified_at), "active": m.active,
            "adapter": None, "created_at": iso(m.created_at), "updated_at": iso(m.updated_at)}


def machine_spec(m: MachineProfile) -> MachineProfileSpec:
    from logengine.model import MachiningKind
    ops = [MachiningKind(o) for o in (m.supported_operations or []) if o in MachiningKind._value2member_map_]
    return MachineProfileSpec(name=m.name, kind=m.kind, max_length_mm=num(m.max_length_mm),
                              max_width_mm=num(m.max_width_mm), max_height_mm=num(m.max_height_mm),
                              supported_operations=ops, status=m.status)


def load_machine(db: Session, ctx: Ctx, machine_id: str, *, lock: bool = False) -> MachineProfile:
    stmt = select(MachineProfile).where(MachineProfile.id == uid(machine_id, "Konetta"),
                                        MachineProfile.organization_id == ctx.org_id)
    if lock:
        stmt = stmt.with_for_update().execution_options(populate_existing=True)
    m = db.scalar(stmt)
    if m is None:
        raise not_found("Konetta")
    return m


def create_machine(db: Session, ctx: Ctx, body: dict[str, Any]) -> MachineProfile:
    if db.scalar(select(MachineProfile.id).where(MachineProfile.organization_id == ctx.org_id,
                                                 MachineProfile.name == body["name"])) is not None:
        raise ApiError(409, "MACHINE_EXISTS", "Samanniminen koneprofiili on jo olemassa.")
    if (db.scalar(select(func.count()).select_from(MachineProfile).where(MachineProfile.organization_id == ctx.org_id))
            or 0) >= 200:
        raise ApiError(409, "LIMIT", "Koneprofiileja voi olla enintään 200.")
    m = MachineProfile(organization_id=ctx.org_id, name=body["name"], kind=body["kind"],
                       max_length_mm=body.get("max_length_mm"), max_width_mm=body.get("max_width_mm"),
                       max_height_mm=body.get("max_height_mm"), supported_operations=sorted(set(body.get("supported_operations") or [])),
                       status="unverified", created_by=ctx.user_id, updated_at=now())
    db.add(m)
    db.flush()
    audit(db, ctx, "machine.create", "machine_profile", str(m.id), {"name": m.name, "kind": m.kind, "status": m.status})
    return m


def update_machine(db: Session, ctx: Ctx, m: MachineProfile, changes: dict[str, Any]) -> MachineProfile:
    """Tekniset rajat muuttava päivitys palauttaa koneen `unverified`-tilaan; `verified` vaatii omistajan ja lähteen."""
    tech = ("kind", "max_length_mm", "max_width_mm", "max_height_mm", "supported_operations")
    tech_changed = False
    for k in tech:
        if k in changes:
            v = sorted(set(changes[k] or [])) if k == "supported_operations" else changes[k]
            if k == "kind" and v is None:
                continue
            old = list(m.supported_operations or []) if k == "supported_operations" else getattr(m, k)
            if (num(old) if k.startswith("max_") else old) != (num(v) if k.startswith("max_") else v):
                tech_changed = True
            setattr(m, k, v)
    if "name" in changes and changes["name"] and changes["name"] != m.name:
        if db.scalar(select(MachineProfile.id).where(MachineProfile.organization_id == ctx.org_id,
                                                     MachineProfile.name == changes["name"])) is not None:
            raise ApiError(409, "MACHINE_EXISTS", "Samanniminen koneprofiili on jo olemassa.")
        m.name = changes["name"]
    if "active" in changes and changes["active"] is not None:
        m.active = bool(changes["active"])
    want = changes.get("status")
    if want == "verified":
        if ctx.role != "owner":
            raise forbidden("Koneprofiilin vahvistaminen vaatii omistajan roolin.")
        src = (changes.get("verification_source") or "").strip()
        if len(src) < 3:
            raise ApiError(422, "VALIDATION_ERROR", "Vahvistus vaatii lähteen (verification_source: esim. koneen käsikirja, "
                           "valmistajan vahvistus).")
        m.status, m.verification_source, m.verified_by, m.verified_at = "verified", src, ctx.user_id, now()
    elif want == "unverified" or tech_changed:
        m.status, m.verified_by, m.verified_at = "unverified", None, None
        if want == "unverified":
            m.verification_source = None
    m.updated_at = now()
    # BUG-033: validointi on tehty koneen silloisilla rajoilla; tekninen muutos, vahvistuksen poisto tai käytöstä poisto
    # mitätöi koneeseen sidotut validoinnit ja pysäyttää niiden varassa vapautetut työt.
    held = 0
    if tech_changed or want == "unverified" or m.active is False:
        held = _invalidate_machine_validations(db, m)
    audit(db, ctx, "machine.update", "machine_profile", str(m.id),
          {"fields": sorted(k for k in changes), "status": m.status, "reset_to_unverified": tech_changed and want != "verified",
           "jobs_held": held})
    return m


def _invalidate_machine_validations(db: Session, m: MachineProfile) -> int:
    t = now()
    vals = db.scalars(select(ProductionValidation).where(ProductionValidation.machine_profile_id == m.id,
                                                         ProductionValidation.invalidated_at.is_(None))
                      .with_for_update().execution_options(populate_existing=True)).all()
    if not vals:
        return 0
    for v in vals:
        v.invalidated_at = t
    ids = [str(v.id) for v in vals]
    jobs = db.scalars(select(ProductionJob).where(
        ProductionJob.project_id.in_(sorted({v.project_id for v in vals})), ProductionJob.status.in_(("released", "in_progress")),
        ProductionJob.release_snapshot["validation_id"].astext.in_(ids)).order_by(ProductionJob.id).with_for_update()
        .execution_options(populate_existing=True)).all()
    return auto_hold(db, jobs, "Validoinnissa käytetyn koneen tiedot muuttuivat", {"machine_profile_id": str(m.id)},
                     "machine_profile_id", str(m.id))


# ------------------------------------------------------------------ hyväksynnät (§14)

APPROVAL_KINDS = ("structural", "manufacturing")


def approval_valid(a: DesignApproval, cur_hash: str) -> bool:
    return a.invalidated_at is None and a.spec_hash == cur_hash


def approval_json(a: DesignApproval, cur_hash: Optional[str] = None) -> dict[str, Any]:
    return {"id": str(a.id), "project_id": str(a.project_id), "version": a.version, "spec_hash": a.spec_hash,
            "kind": a.kind, "approver_name": a.approver_name, "qualification": a.qualification, "note": a.note,
            "approved_at": iso(a.approved_at), "invalidated_at": iso(a.invalidated_at),
            "invalidated_reason": a.invalidated_reason,
            "valid": approval_valid(a, cur_hash) if cur_hash is not None else a.invalidated_at is None}


def create_approval(db: Session, ctx: Ctx, project: Project, kind: str, approver_name: str, qualification: Optional[str],
                    note: Optional[str]) -> DesignApproval:
    """Tallentaa hyväksynnän projektin NYKYISELLE versiolle. Rakennesuunnittelijan hyväksyntä vaatii pätevyystiedon:
    AI ei korvaa pätevää suunnittelijaa (§14); omistaja kirjaa, kuka hyväksyi."""
    if kind not in APPROVAL_KINDS:
        raise ApiError(422, "VALIDATION_ERROR", f"kind on {' | '.join(APPROVAL_KINDS)}.")
    if kind == "structural" and not (qualification and qualification.strip()):
        raise ApiError(422, "VALIDATION_ERROR", "Rakennesuunnittelijan hyväksyntä vaatii pätevyystiedon (qualification).")
    pv = psvc.version_row(db, project)
    for old in db.scalars(select(DesignApproval).where(DesignApproval.project_id == project.id,
                                                       DesignApproval.kind == kind,
                                                       DesignApproval.invalidated_at.is_(None)).with_for_update().execution_options(populate_existing=True)):
        if old.spec_hash == pv.spec_hash:
            old.invalidated_at, old.invalidated_reason = now(), "Korvattu uudemmalla hyväksynnällä"
    a = DesignApproval(organization_id=ctx.org_id, project_id=project.id, version=pv.version, spec_hash=pv.spec_hash,
                       kind=kind, approver_user_id=ctx.user_id, approver_name=approver_name.strip(),
                       qualification=(qualification or "").strip() or None, note=note)
    db.add(a)
    db.flush()
    audit(db, ctx, f"approval.{kind}", "design_approval", str(a.id),
          {"project_id": str(project.id), "version": pv.version, "spec_hash": pv.spec_hash,
           "approver_name": a.approver_name})
    return a


def revoke_approval(db: Session, ctx: Ctx, approval_id: str, reason: Optional[str]) -> DesignApproval:
    """Peruu hyväksynnän. BUG-034: samalle spec_hashille vapautetut/käynnissä olevat työt pysäytetään (`on_hold`,
    `auto_hold`), koska ilman voimassa olevaa rakenne- ja valmistusteknistä hyväksyntää työ ei saa edetä (§14, D-014)."""
    a0 = db.scalar(select(DesignApproval).where(DesignApproval.id == uid(approval_id, "Hyväksyntää"),
                                                DesignApproval.organization_id == ctx.org_id))
    if a0 is None:
        raise not_found("Hyväksyntää")
    psvc.get_project(db, ctx, str(a0.project_id), for_update=True)          # lukitusjärjestys: projekti → hyväksyntä → työ
    a = db.scalar(select(DesignApproval).where(DesignApproval.id == a0.id).with_for_update()
                  .execution_options(populate_existing=True))
    if a.invalidated_at is not None:
        raise ApiError(409, "INVALID_STATE", "Hyväksyntä on jo mitätöity.")
    a.invalidated_at, a.invalidated_reason = now(), (reason or "Peruttu käsin")[:200]
    held = auto_hold(db, db.scalars(select(ProductionJob).where(
        ProductionJob.project_id == a.project_id, ProductionJob.spec_hash == a.spec_hash,
        ProductionJob.status.in_(("released", "in_progress"))).order_by(ProductionJob.id).with_for_update()
        .execution_options(populate_existing=True)).all(),
        f"Hyväksyntä ({a.kind}) peruttu", {"approval_id": str(a.id), "kind": a.kind}, "approval_id", str(a.id))
    audit(db, ctx, "approval.revoke", "design_approval", str(a.id),
          {"kind": a.kind, "reason": a.invalidated_reason, "jobs_held": held})
    return a


def valid_approval(db: Session, project_id: uuid.UUID, kind: str, spec_hash: str) -> Optional[DesignApproval]:
    return db.scalar(select(DesignApproval).where(
        DesignApproval.project_id == project_id, DesignApproval.kind == kind, DesignApproval.spec_hash == spec_hash,
        DesignApproval.invalidated_at.is_(None)).order_by(DesignApproval.approved_at.desc()).limit(1))


def on_spec_changed(db: Session, project: Project, version: int, spec_hash: Optional[str]) -> None:
    """Suunnitelman muutos (uusi versio, undo/redo, palautus) mitätöi hyväksynnät ja validoinnit, jotka on tehty muulle
    spec_hashille, ja pysäyttää vapautetut/käynnissä olevat työt (on_hold). Portti tarkistaa hashin myös erikseen."""
    if spec_hash is None:
        return
    t = now()
    reason = f"Suunnitelma muuttui (versio {version})"
    db.execute(update(DesignApproval).where(DesignApproval.project_id == project.id, DesignApproval.invalidated_at.is_(None),
                                            DesignApproval.spec_hash != spec_hash)
               .values(invalidated_at=t, invalidated_reason=reason))
    db.execute(update(ProductionValidation).where(ProductionValidation.project_id == project.id,
                                                  ProductionValidation.invalidated_at.is_(None),
                                                  ProductionValidation.spec_hash != spec_hash)
               .values(invalidated_at=t))
    jobs = db.scalars(select(ProductionJob).where(ProductionJob.project_id == project.id,
                                                  ProductionJob.status.in_(("released", "in_progress")),
                                                  ProductionJob.spec_hash != spec_hash).with_for_update()
                      .execution_options(populate_existing=True)).all()
    auto_hold(db, jobs, reason, {"version": version}, "project_version", version)


def auto_hold(db: Session, jobs, reason: str, data: dict[str, Any], audit_key: str = "reason", audit_val: Any = None) -> int:
    """Pysäyttää vapautetut/käynnissä olevat työt (on_hold, `auto_hold`-tapahtuma + audit). Käyttö: suunnitelman muutos,
    hyväksynnän peruutus (BUG-034), validoinnissa käytetyn koneen muutos (BUG-033). Vapautus vaatii portin uudelleen."""
    t = now()
    n = 0
    for j in jobs:
        if j.status not in ("released", "in_progress"):
            continue
        before = j.status
        j.status, j.hold_reason, j.updated_at = "on_hold", f"{reason}: vapautus on mitätöity", t
        db.add(ProductionEvent(job_id=j.id, organization_id=j.organization_id, kind="job", action="auto_hold",
                               from_status=before, to_status="on_hold", note=j.hold_reason, data=data))
        db.add(AuditLog(organization_id=j.organization_id, user_id=None, action="production_job.auto_hold",
                        entity_type="production_job", entity_id=str(j.id),
                        data={"from": before, "to": "on_hold", audit_key: audit_val if audit_val is not None else reason}))
        n += 1
    return n


# ------------------------------------------------------------------ validointi

def validation_json(v: ProductionValidation, cur_hash: Optional[str] = None) -> dict[str, Any]:
    valid = v.invalidated_at is None and (cur_hash is None or v.spec_hash == cur_hash)
    return {"id": str(v.id), "project_id": str(v.project_id), "version": v.version, "spec_hash": v.spec_hash,
            "machine_profile_id": str(v.machine_profile_id) if v.machine_profile_id else None, "status": v.status,
            "checks": v.checks, "manual_checks": v.manual_checks, "created_at": iso(v.created_at),
            "approved_at": iso(v.approved_at), "manual_confirmed": v.manual_confirmed,
            "invalidated_at": iso(v.invalidated_at), "valid": valid,
            "approved": v.approved_at is not None and valid}


def run_validation(db: Session, ctx: Ctx, project: Project, machine_id: Optional[uuid.UUID]) -> ProductionValidation:
    """Ajaa deterministisen valmistusvalidoinnin (engine) projektin nykyiselle versiolle. Ei hyväksy mitään."""
    pv = psvc.version_row(db, project)
    spec = psvc.spec_of(pv)
    model = eng.model_for(spec)
    lib = eng.library(spec.manufacturer)
    machine = None
    if machine_id is not None:
        m = db.scalar(select(MachineProfile).where(MachineProfile.id == machine_id,
                                                   MachineProfile.organization_id == ctx.org_id))
        if m is None:
            raise not_found("Konetta")
        machine = machine_spec(m)
    reasons = [{"code": r["code"], "message": r["message"], "entity_id": r.get("entity_id"), "severity": r["severity"]}
               for r in ss.production_reasons(db, project)]
    rep = validate_for_production(model, lib, machine, load_tolerances(spec.manufacturer), blocking_reasons=reasons)
    v = ProductionValidation(organization_id=ctx.org_id, project_id=project.id, version=pv.version,
                             spec_hash=pv.spec_hash, machine_profile_id=machine_id, status=rep.status,
                             checks=[c.model_dump(mode="json") for c in rep.checks], manual_checks=rep.manual_checks,
                             created_by=ctx.user_id)
    db.add(v)
    db.flush()
    audit(db, ctx, "validation.run", "production_validation", str(v.id),
          {"project_id": str(project.id), "version": pv.version, "status": v.status,
           "machine_profile_id": str(machine_id) if machine_id else None})
    return v


def approve_validation(db: Session, ctx: Ctx, validation_id: str, confirm_manual: bool) -> ProductionValidation:
    v = db.scalar(select(ProductionValidation).where(ProductionValidation.id == uid(validation_id, "Validointia"),
                                                     ProductionValidation.organization_id == ctx.org_id).with_for_update().execution_options(populate_existing=True))
    if v is None:
        raise not_found("Validointia")
    project = psvc.get_project(db, ctx, str(v.project_id))
    cur = psvc.version_row(db, project)
    if v.approved_at is not None:
        raise ApiError(409, "INVALID_STATE", "Validointi on jo hyväksytty.")
    if v.invalidated_at is not None or v.spec_hash != cur.spec_hash:
        raise ApiError(409, "STALE", "Validointi on vanhentunut: suunnitelma on muuttunut. Aja validointi uudelleen.")
    if v.status != "passed":
        raise ApiError(409, "VALIDATION_NOT_PASSED", f"Validointia ei voi hyväksyä tilassa '{v.status}': korjaa epäonnistuneet "
                       "tai vahvistamattomat tarkistukset ja aja validointi uudelleen.",
                       details={"status": v.status, "open_checks": [c["code"] for c in v.checks if c["status"] in ("failed", "unverified")]})
    if v.manual_checks and not confirm_manual:
        raise ApiError(422, "MANUAL_CHECKS_REQUIRED", "Hyväksyntä vaatii käsin tehtävien tarkistusten kuittauksen "
                       "(confirm_manual_checks=true).", details={"manual_checks": v.manual_checks})
    v.approved_by, v.approved_at, v.manual_confirmed = ctx.user_id, now(), bool(v.manual_checks)
    audit(db, ctx, "validation.approve", "production_validation", str(v.id),
          {"project_id": str(v.project_id), "version": v.version, "manual_checks": v.manual_checks})
    return v


def valid_validation(db: Session, project_id: uuid.UUID, spec_hash: str) -> Optional[ProductionValidation]:
    return db.scalar(select(ProductionValidation).where(
        ProductionValidation.project_id == project_id, ProductionValidation.spec_hash == spec_hash,
        ProductionValidation.status == "passed", ProductionValidation.approved_at.is_not(None),
        ProductionValidation.invalidated_at.is_(None)).order_by(ProductionValidation.approved_at.desc()).limit(1))


# ------------------------------------------------------------------ vapautusportti

def release_reasons(db: Session, job: ProductionJob, order: Order, project: Project) -> list[dict[str, Any]]:
    """Kaikki syyt, joiden vuoksi työtä (tai valmistustiedostoja) ei saa vapauttaa. Tyhjä lista = portti auki.
    Tätä ei voi ohittaa: release-toiminto ja valmistustiedostojen vienti kutsuvat samaa funktiota."""
    out: list[dict[str, Any]] = []

    def add(code: str, message: str, **details: Any) -> None:
        out.append({"code": code, "message": message, **({"details": details} if details else {})})

    if job.species is None:                    # BUG-039: pintapuu on tilauksen ominaisuus (§2): valinta tai "any" (mikä tahansa)
        add("SPECIES_MISSING", "Puulaji puuttuu: valitse pine | spruce tai 'any' (mikä tahansa puulaji) ennen vapautusta.")
    if order.status not in ("confirmed", "in_production"):
        add("ORDER_NOT_CONFIRMED", f"Tilaus ei ole vahvistettu (tila: {order.status}).", status=order.status)
    cur = psvc.version_row(db, project)
    stale = cur.spec_hash != job.spec_hash
    if stale:
        add("STALE", "Suunnitelma on muuttunut tilauksen jälkeen: luo uusi tarjous, tilaus ja työ nykyisestä versiosta.",
            job_version=job.version, current_version=cur.version)
    blocked = ss.production_reasons(db, project)
    if blocked:
        add("PRODUCTION_BLOCKED", "Malli on production_blocked: simuloidut tai puuttuvat tekniset tiedot (D-013, §14).",
            reasons=blocked)
    if not stale:
        val_ok = valid_validation(db, job.project_id, job.spec_hash)
        if val_ok is not None:
            # BUG-033: validoinnissa käytetyn koneen on edelleen oltava vahvistettu ja käytössä
            mp = (db.get(MachineProfile, val_ok.machine_profile_id, populate_existing=True)
                  if val_ok.machine_profile_id else None)
            if mp is None or mp.status != "verified" or not mp.active:
                add("VALIDATION_MACHINE_CHANGED", "Validoinnissa käytetty kone on muuttunut, poistettu tai vahvistamaton: "
                    "vahvista kone ja aja validointi uudelleen.", machine_profile_id=str(val_ok.machine_profile_id)
                    if val_ok.machine_profile_id else None)
        if val_ok is None:
            last = db.scalar(select(ProductionValidation.status).where(
                ProductionValidation.project_id == job.project_id, ProductionValidation.spec_hash == job.spec_hash,
                ProductionValidation.invalidated_at.is_(None)).order_by(ProductionValidation.created_at.desc()).limit(1))
            add("VALIDATION_NOT_APPROVED", "Valmistusvalidointia ei ole ajettu ja hyväksytty tälle versiolle.",
                latest_status=last)
        for kind, label in (("structural", "Rakennesuunnittelijan"), ("manufacturing", "Valmistusteknisen")):
            if valid_approval(db, job.project_id, kind, job.spec_hash) is None:
                add(f"APPROVAL_MISSING_{kind.upper()}", f"{label} hyväksyntä puuttuu tai on mitätöity (§14).", kind=kind)
    q = db.get(Quotation, order.quotation_id)
    if q is None or q.status != "accepted" or (q.spec_hash or "") != job.spec_hash:
        add("CUSTOMER_APPROVAL_MISSING", "Asiakkaan hyväksymää tarjousta tälle versiolle ei ole.")
    return out


def gate_error(reasons: list[dict[str, Any]], what: str = "vapautus") -> ApiError:
    """PRODUCTION_BLOCKED, jos syy on mallin tila (D-013); muuten RELEASE_BLOCKED. `details.reasons` listaa kaikki."""
    code = "PRODUCTION_BLOCKED" if any(r["code"] == "PRODUCTION_BLOCKED" for r in reasons) else "RELEASE_BLOCKED"
    return ApiError(409, code, f"Valmistuksen {what} on estetty: {len(reasons)} ehto(a) ei täyty. Estoa ei voi ohittaa.",
                    details={"reasons": reasons})


# ------------------------------------------------------------------ tuotantotyöt

def job_logs(db: Session, job: ProductionJob):
    pv = db.scalar(select(ProjectVersion).where(ProjectVersion.project_id == job.project_id,
                                                ProjectVersion.version == job.version))
    if pv is None:
        raise not_found("Versiota")
    spec = psvc.spec_of(pv)
    return spec, eng.model_for(spec)


def load_job(db: Session, ctx: Ctx, job_id: str, *, lock: bool = False) -> ProductionJob:
    stmt = select(ProductionJob).where(ProductionJob.id == uid(job_id, "Tuotantotyötä"),
                                       ProductionJob.organization_id == ctx.org_id)
    if lock:
        stmt = stmt.with_for_update().execution_options(populate_existing=True)
    j = db.scalar(stmt)
    if j is None:
        raise not_found("Tuotantotyötä")
    return j


def new_token() -> str:
    return secrets.token_urlsafe(9)      # 12 merkkiä, 72 bittiä


def qr_url(token: str) -> str:
    return f"{get_settings().PUBLIC_BASE_URL.rstrip('/')}/q/{token}"


def create_job(db: Session, ctx: Ctx, order: Order, note: Optional[str], planned_start: Optional[date],
               species: Optional[str]) -> ProductionJob:
    """Luo työn LUONNOKSENA tilauksesta (tilaus voi olla missä tahansa tilassa paitsi peruttu). Luo vaiheet ja QR-tarrat."""
    if order.status == "cancelled":
        raise invalid("create_job", order.status, ("draft", "confirmed", "in_production", "delivered", "completed"))
    if db.scalar(select(ProductionJob.id).where(ProductionJob.order_id == order.id, ProductionJob.status != "cancelled")):
        raise ApiError(409, "JOB_EXISTS", "Tilaukselle on jo aktiivinen tuotantotyö.")
    project = db.scalar(select(Project).where(Project.id == order.project_id, Project.organization_id == ctx.org_id))
    if project is None:
        raise not_found("Projektia")
    job = psvc._insert_numbered(db, ctx, ProductionJob, "TYO", lambda number: ProductionJob(
        organization_id=ctx.org_id, number=number, order_id=order.id, project_id=project.id, version=order.version,
        spec_hash=order.spec_hash, status="draft", note=note, planned_start=planned_start, species=species,
        created_by=ctx.user_id, updated_at=now()))
    spec, model = job_logs(db, job)
    if model.spec_hash != order.spec_hash:
        raise ApiError(409, "STALE", "Tilauksen versiota ei voi enää muodostaa samalla hashilla (kirjasto muuttunut).")
    if len(model.logs) > MAX_LABELS_PER_JOB:
        raise ApiError(409, "LIMIT", f"Työssä voi olla enintään {MAX_LABELS_PER_JOB} hirttä.")
    for lg in sorted(model.logs, key=lambda l: (l.assembly_order, l.number, l.id)):
        db.add(ProductionLabel(job_id=job.id, organization_id=ctx.org_id, token=new_token(), log_id=lg.id,
                               number=lg.number, floor_id=lg.floor_id, wall_id=lg.wall_id, course=lg.course,
                               assembly_order=lg.assembly_order, profile_id=lg.profile_id, length_mm=lg.length_mm))
    for i, kind in enumerate(STEP_KINDS, 1):
        db.add(ProductionStep(job_id=job.id, organization_id=ctx.org_id, kind=kind, seq=i, status="pending",
                              estimated_minutes=estimate_step_minutes(kind, model.logs), estimate_basis=ESTIMATE_BASIS))
    db.flush()
    job_event(db, ctx, job, "job", "create", to="draft", data={"order_id": str(order.id), "logs": len(model.logs)})
    audit(db, ctx, "production_job.create", "production_job", str(job.id),
          {"number": job.number, "order_id": str(order.id), "version": job.version, "logs": len(model.logs)})
    return job


def steps_of(db: Session, job_ids: list[uuid.UUID]) -> dict[uuid.UUID, list[ProductionStep]]:
    out: dict[uuid.UUID, list[ProductionStep]] = {}
    for s in db.scalars(select(ProductionStep).where(ProductionStep.job_id.in_(job_ids))
                        .order_by(ProductionStep.job_id, ProductionStep.seq)):
        out.setdefault(s.job_id, []).append(s)
    return out


def step_json(s: ProductionStep, done: int, total: int, machine_name: Optional[str] = None) -> dict[str, Any]:
    return {"id": str(s.id), "kind": s.kind, "label": STEP_FI[s.kind], "seq": s.seq, "status": s.status,
            "status_label": STEP_STATUS_FI[s.status], "machine_profile_id": str(s.machine_profile_id) if s.machine_profile_id else None,
            "machine_name": machine_name, "queue_position": s.queue_position, "estimated_minutes": s.estimated_minutes,
            "estimate_basis": s.estimate_basis, "progress": {"done": done, "total": total},
            "started_at": iso(s.started_at), "finished_at": iso(s.finished_at), "skip_reason": s.skip_reason}


def scan_counts(db: Session, job_id: uuid.UUID) -> dict[str, int]:
    return {k: n for k, n in db.execute(select(ProductionScan.step_kind, func.count()).where(ProductionScan.job_id == job_id)
                                        .group_by(ProductionScan.step_kind))}


def label_total(db: Session, job_id: uuid.UUID) -> int:
    return db.scalar(select(func.count()).select_from(ProductionLabel).where(ProductionLabel.job_id == job_id)) or 0


def job_json(db: Session, job: ProductionJob, *, detail: bool = False, cur_hash: Optional[str] = None,
             order_number: Optional[str] = None, steps: Optional[list[ProductionStep]] = None) -> dict[str, Any]:
    out = {"id": str(job.id), "number": job.number, "status": job.status, "status_label": JOB_STATUS_FI[job.status],
           "order_id": str(job.order_id), "order_number": order_number, "project_id": str(job.project_id),
           "version": job.version, "spec_hash": job.spec_hash,
           "stale": cur_hash is not None and cur_hash != job.spec_hash, "note": job.note,
           "planned_start": iso(job.planned_start), "species": job.species, "released_at": iso(job.released_at),
           "hold_reason": job.hold_reason, "cancel_reason": job.cancel_reason, "completed_at": iso(job.completed_at),
           "created_at": iso(job.created_at), "updated_at": iso(job.updated_at)}
    if detail:
        steps = steps if steps is not None else steps_of(db, [job.id]).get(job.id, [])
        counts = scan_counts(db, job.id)
        total = label_total(db, job.id)
        names = {m.id: m.name for m in db.scalars(select(MachineProfile).where(
            MachineProfile.id.in_([s.machine_profile_id for s in steps if s.machine_profile_id])))} if steps else {}
        out["steps"] = [step_json(s, counts.get(s.kind, 0), total, names.get(s.machine_profile_id)) for s in steps]
        out["labels_total"] = total
        out["stock"] = {"cutting_plan_saved": job.cutting_plan is not None, "issued_at": iso(job.stock_issued_at),
                        "offcuts_returned_at": iso(job.offcuts_returned_at)}
        out["packing_plan_saved"] = job.packing_plan is not None
        out["open_deviations"] = db.scalar(select(func.count()).select_from(QualityDeviation).where(
            QualityDeviation.job_id == job.id, QualityDeviation.status != "resolved")) or 0
    elif steps:
        cur = next((s for s in steps if s.status in ("in_progress", "pending")), None)
        out["current_step"] = cur.kind if cur else None
    return out


def list_jobs(db: Session, ctx: Ctx, status: Optional[str], order_id: Optional[uuid.UUID], limit: int, offset: int):
    cond = [ProductionJob.organization_id == ctx.org_id]
    if status:
        cond.append(ProductionJob.status == status)
    if order_id:
        cond.append(ProductionJob.order_id == order_id)
    total = db.scalar(select(func.count()).select_from(ProductionJob).where(*cond)) or 0
    rows = db.execute(select(ProductionJob, Order.number, ProjectVersion.spec_hash)
                      .join(Order, Order.id == ProductionJob.order_id)
                      .join(Project, Project.id == ProductionJob.project_id)
                      .join(ProjectVersion, and_(ProjectVersion.project_id == Project.id,
                                                 ProjectVersion.version == Project.current_version))
                      .where(*cond).order_by(ProductionJob.created_at.desc(), ProductionJob.id)
                      .limit(limit).offset(offset)).all()
    st = steps_of(db, [j.id for j, _, _ in rows]) if rows else {}
    return [job_json(db, j, cur_hash=h, order_number=n, steps=st.get(j.id)) for j, n, h in rows], total


def job_detail(db: Session, job: ProductionJob) -> dict[str, Any]:
    project = db.get(Project, job.project_id)
    cur = psvc.version_row(db, project)
    order = db.get(Order, job.order_id)
    out = job_json(db, job, detail=True, cur_hash=cur.spec_hash, order_number=order.number if order else None)
    if job.status in ("draft", "on_hold"):
        reasons = release_reasons(db, job, order, project)
        out["release_check"] = {"ready": not reasons, "reasons": reasons}
    return out


def tolerances_missing(db: Session, job: ProductionJob) -> bool:
    """SEC-039: toleranssit puuttuvat/vahvistamatta (OQ-V-006) tai jokin työn tarkastus on `tolerance_missing`."""
    tol = load_tolerances(db.get(Project, job.project_id).manufacturer)
    if tol is None or not getattr(tol, "confirmed", False):
        return True
    return db.scalar(select(QualityInspection.id).where(QualityInspection.job_id == job.id,
                                                       QualityInspection.status == "tolerance_missing").limit(1)) is not None


def job_transition(db: Session, ctx: Ctx, job: ProductionJob, action: str, note: Optional[str],
                   extra: Optional[dict[str, Any]] = None) -> ProductionJob:
    """`extra`: release → `species` (pine | spruce | any), complete → `acknowledge_missing_tolerances` (bool)."""
    extra = extra or {}
    allowed, target = JOB_TRANSITIONS[action]
    if job.status not in allowed:
        raise invalid(action, job.status, allowed)
    if action == "release" and extra.get("species"):
        job.species = extra["species"]
    if action in ("cancel", "hold") and (note is None or len(note.strip()) < 3):
        raise ApiError(422, "VALIDATION_ERROR", "Syy (note, vähintään 3 merkkiä) vaaditaan.")
    before, t = job.status, now()
    snapshot = None
    if action == "release":
        order = db.scalar(select(Order).where(Order.id == job.order_id).with_for_update().execution_options(populate_existing=True))
        project = db.get(Project, job.project_id)
        reasons = release_reasons(db, job, order, project)
        if reasons:
            audit(db, ctx, "production_job.release.refused", "production_job", str(job.id),
                  {"codes": [r["code"] for r in reasons]})
            job_event(db, ctx, job, "job", "release_refused", frm=before, data={"codes": [r["code"] for r in reasons]})
            db.commit()
            raise gate_error(reasons)
        val = valid_validation(db, job.project_id, job.spec_hash)
        ap = {k: valid_approval(db, job.project_id, k, job.spec_hash) for k in APPROVAL_KINDS}
        snapshot = {"validation_id": str(val.id), "approvals": {k: str(a.id) for k, a in ap.items()},
                    "order_id": str(order.id), "spec_hash": job.spec_hash}
        job.release_snapshot, job.released_by, job.released_at, job.hold_reason = snapshot, ctx.user_id, t, None
    ack_tol = False
    if action == "complete":
        steps = steps_of(db, [job.id]).get(job.id, [])
        open_steps = [s.kind for s in steps if s.status not in ("done", "skipped")]
        if open_steps:
            raise ApiError(409, "INCOMPLETE", "Kaikkia työvaiheita ei ole tehty.", details={"open_steps": open_steps})
        n_dev = db.scalar(select(func.count()).select_from(QualityDeviation).where(
            QualityDeviation.job_id == job.id, QualityDeviation.status != "resolved")) or 0
        if n_dev:
            raise ApiError(409, "OPEN_DEVIATIONS", "Ratkaisemattomia laatupoikkeamia.", details={"open_deviations": n_dev})
        from .inventory import unissued_reservations
        if unissued_reservations(db, job.id):
            raise ApiError(409, "STOCK_NOT_ISSUED", "Varastovaraus on ottamatta (issue) tai vapauttamatta.")
        if tolerances_missing(db, job):          # SEC-039: laatua ei ole voitu varmentaa mittatoleransseilla → kuittaus
            if not extra.get("acknowledge_missing_tolerances"):
                raise ApiError(409, "TOLERANCES_UNACKNOWLEDGED", "Toleranssit puuttuvat tai ovat vahvistamatta (OQ-V-006): "
                               "mittatarkastusta ei ole voitu arvioida. Valmistuminen vaatii kuittauksen "
                               "acknowledge_missing_tolerances=true.", details={"requires": "acknowledge_missing_tolerances"})
            ack_tol = True
        job.completed_at = t
    if action == "hold":
        job.hold_reason = note.strip()
    if action == "cancel":
        job.cancel_reason = note.strip()
        from .inventory import release_reservations
        release_reservations(db, ctx, job, reason="Työ peruttu")
    job.status, job.updated_at = target, t
    flags = {"acknowledged_missing_tolerances": True} if ack_tol else {}
    job_event(db, ctx, job, "job", action, frm=before, to=target, note=note, data={**(snapshot or {}), **flags})
    audit(db, ctx, f"production_job.{action}", "production_job", str(job.id),
          {"number": job.number, "from": before, "to": target, **({"note": note} if note else {}),
           **({"snapshot": snapshot} if snapshot else {}), **flags})
    return job


def cancel_jobs_for_order(db: Session, ctx: Ctx, order: Order, note: str) -> int:
    """Tilauksen peruutus peruu sen aktiiviset tuotantotyöt (vapauttaa varaukset). Valmis työ jää ennalleen."""
    n = 0
    for j in db.scalars(select(ProductionJob).where(ProductionJob.order_id == order.id,
                                                    ProductionJob.status.in_(("draft", "released", "in_progress", "on_hold")))
                        .with_for_update().execution_options(populate_existing=True)):
        job_transition(db, ctx, j, "cancel", note)
        n += 1
    return n


def refuse_manufacturing_files(db: Session, ctx: Ctx, job: ProductionJob, fmt: str) -> None:
    """Valmistustiedostojen (CNC/BTLx/DXF/STEP/IFC) vienti: portti kuten vapautuksessa; kun portti on auki, tiedostoa ei silti
    voida tuottaa, koska konekohtaisia adaptereita ei ole (§9). Aina virhe; molemmat tapaukset kirjataan."""
    order = db.get(Order, job.order_id)
    project = db.get(Project, job.project_id)
    reasons = release_reasons(db, job, order, project)
    if job.status not in ("released", "in_progress"):
        reasons.append({"code": "JOB_NOT_RELEASED", "message": f"Työ ei ole vapautettu (tila: {job.status}).",
                        "details": {"status": job.status}})
    audit(db, ctx, "manufacturing_files.refused", "production_job", str(job.id),
          {"format": fmt, "codes": [r["code"] for r in reasons] or ["NO_ADAPTER"]})
    db.commit()
    if reasons:
        raise gate_error(reasons, "tiedostojen vienti")
    raise ApiError(501, "NOT_IMPLEMENTED", f"Valmistustiedostoa '{fmt}' ei voida muodostaa: konekohtaista adapteria ei ole, "
                   "koska koneen rajapintaa ei ole varmistettu (CLAUDE.md §9). Jatkotyö.",
                   details={"format": fmt, "adapters": []})


# ------------------------------------------------------------------ vaiheet ja jonot

def load_step(db: Session, job: ProductionJob, kind: str, *, lock: bool = False) -> ProductionStep:
    if kind not in STEP_KINDS:
        raise not_found("Työvaihetta")
    stmt = select(ProductionStep).where(ProductionStep.job_id == job.id, ProductionStep.kind == kind)
    if lock:
        stmt = stmt.with_for_update().execution_options(populate_existing=True)
    s = db.scalar(stmt)
    if s is None:
        raise not_found("Työvaihetta")
    return s


def _require_active(db: Session, job: ProductionJob) -> None:
    if job.status not in ("released", "in_progress"):
        raise ApiError(409, "JOB_NOT_ACTIVE", f"Työ ei ole vapautettu tuotantoon (tila: {job.status}).",
                       details={"status": job.status})
    cur = psvc.version_row(db, db.get(Project, job.project_id))
    if cur.spec_hash != job.spec_hash:
        raise ApiError(409, "STALE", "Suunnitelma on muuttunut työn vapautuksen jälkeen; työ on pysäytettävä.")


def _begin(db: Session, ctx: Ctx, job: ProductionJob, step: ProductionStep) -> None:
    if step.status == "pending":
        step.status, step.started_at, step.started_by = "in_progress", now(), ctx.user_id
        job_event(db, ctx, job, "step", "start", frm="pending", to="in_progress", step=step.kind)
    if job.status == "released":
        job.status, job.updated_at = "in_progress", now()
        job_event(db, ctx, job, "job", "start", frm="released", to="in_progress")


def start_step(db: Session, ctx: Ctx, job: ProductionJob, kind: str) -> ProductionStep:
    _require_active(db, job)
    step = load_step(db, job, kind, lock=True)
    if step.status != "pending":
        raise invalid("start_step", step.status, ("pending",))
    # BUG-045: kaikkien aiempien ei-ohitettujen vaiheiden on oltava vähintään käynnissä (in_progress) tai valmiita (done);
    # vaiheet voivat limittyä (hirsikohtainen skannausjärjestys valvoo edelleen), mutta vaihetta ei voi hypätä yli.
    prev = [s for s in steps_of(db, [job.id])[job.id] if s.seq < step.seq and s.status == "pending"]
    if prev:
        raise ApiError(409, "PREVIOUS_STEP_MISSING", "Aiempia työvaiheita ei ole aloitettu.",
                       details={"previous_steps": [p.kind for p in prev]})
    _begin(db, ctx, job, step)
    audit(db, ctx, "production_step.start", "production_step", str(step.id), {"job": job.number, "step": kind})
    return step


def finish_step(db: Session, ctx: Ctx, job: ProductionJob, kind: str) -> ProductionStep:
    _require_active(db, job)
    step = load_step(db, job, kind, lock=True)
    if step.status not in ("in_progress", "pending"):
        raise invalid("finish_step", step.status, ("pending", "in_progress"))
    total = label_total(db, job.id)
    done = scan_counts(db, job.id).get(kind, 0)
    if done < total:
        raise ApiError(409, "INCOMPLETE", f"Vaihe on kesken: {done}/{total} hirttä skannattu.",
                       details={"done": done, "total": total})
    _begin(db, ctx, job, step)
    _finish(db, ctx, job, step, auto=False)
    return step


def _finish(db: Session, ctx: Ctx, job: ProductionJob, step: ProductionStep, *, auto: bool) -> None:
    step.status, step.finished_at, step.finished_by = "done", now(), ctx.user_id
    job_event(db, ctx, job, "step", "finish", frm="in_progress", to="done", step=step.kind, data={"auto": auto})
    audit(db, ctx, "production_step.finish", "production_step", str(step.id),
          {"job": job.number, "step": step.kind, "auto": auto})


def skip_step(db: Session, ctx: Ctx, job: ProductionJob, kind: str, note: Optional[str]) -> ProductionStep:
    _require_active(db, job)
    if kind not in STEP_SKIPPABLE:
        raise ApiError(409, "NOT_SKIPPABLE", f"Vaihetta ei voi ohittaa (ohitettavissa: {', '.join(STEP_SKIPPABLE)}).")
    if note is None or len(note.strip()) < 3:
        raise ApiError(422, "VALIDATION_ERROR", "Ohituksen syy (note, vähintään 3 merkkiä) vaaditaan.")
    step = load_step(db, job, kind, lock=True)
    if step.status != "pending":
        raise invalid("skip_step", step.status, ("pending",))
    step.status, step.skip_reason, step.finished_at = "skipped", note.strip(), now()
    job_event(db, ctx, job, "step", "skip", frm="pending", to="skipped", step=kind, note=note)
    audit(db, ctx, "production_step.skip", "production_step", str(step.id), {"job": job.number, "step": kind, "note": note})
    return step


def assign_machine(db: Session, ctx: Ctx, job: ProductionJob, kind: str, machine_id: Optional[uuid.UUID],
                   position: Optional[int]) -> ProductionStep:
    if job.status in ("completed", "cancelled"):
        raise invalid("assign_machine", job.status, ("draft", "released", "in_progress", "on_hold"))
    step = load_step(db, job, kind, lock=True)
    if step.status in ("done", "skipped"):
        raise invalid("assign_machine", step.status, ("pending", "in_progress"))
    if machine_id is None:
        step.machine_profile_id, step.queue_position = None, None
    else:
        m = db.scalar(select(MachineProfile).where(MachineProfile.id == machine_id,
                                                   MachineProfile.organization_id == ctx.org_id).with_for_update().execution_options(populate_existing=True))
        if m is None or not m.active:
            raise not_found("Konetta")
        if m.kind not in STEP_MACHINE_KINDS[kind]:
            raise ApiError(422, "VALIDATION_ERROR", f"Vaiheeseen '{kind}' sopivat konelajit: {', '.join(STEP_MACHINE_KINDS[kind])}.")
        if position is None:
            position = (db.scalar(select(func.coalesce(func.max(ProductionStep.queue_position), 0)).where(
                ProductionStep.machine_profile_id == m.id)) or 0) + 1
        else:
            # siirrä jonossa olevia eteenpäin
            db.execute(update(ProductionStep).where(ProductionStep.machine_profile_id == m.id,
                                                    ProductionStep.id != step.id,
                                                    ProductionStep.queue_position >= position)
                       .values(queue_position=ProductionStep.queue_position + 1))
        step.machine_profile_id, step.queue_position = m.id, position
    job_event(db, ctx, job, "step", "assign", step=kind, data={"machine_profile_id": str(machine_id) if machine_id else None,
                                                                "position": step.queue_position})
    audit(db, ctx, "production_step.assign", "production_step", str(step.id),
          {"job": job.number, "step": kind, "machine_profile_id": str(machine_id) if machine_id else None,
           "position": step.queue_position})
    return step


def queue(db: Session, ctx: Ctx, machine_id: Optional[uuid.UUID], limit: int, offset: int):
    """Konejonot: avoimet vaiheet koneittain jonojärjestyksessä (kesto = simulated-luonnosarvio)."""
    cond = [ProductionStep.organization_id == ctx.org_id, ProductionStep.machine_profile_id.is_not(None),
            ProductionStep.status.in_(("pending", "in_progress")),
            ProductionJob.status.in_(("released", "in_progress", "on_hold"))]
    if machine_id is not None:
        cond.append(ProductionStep.machine_profile_id == machine_id)
    base = select(ProductionStep, ProductionJob, MachineProfile).join(ProductionJob, ProductionJob.id == ProductionStep.job_id) \
        .join(MachineProfile, MachineProfile.id == ProductionStep.machine_profile_id).where(*cond)
    total = db.scalar(select(func.count()).select_from(ProductionStep).join(
        ProductionJob, ProductionJob.id == ProductionStep.job_id).where(*cond)) or 0
    rows = db.execute(base.order_by(MachineProfile.name, ProductionStep.queue_position.asc().nulls_last(),
                                    ProductionJob.created_at, ProductionStep.seq).limit(limit).offset(offset)).all()
    items = [{"machine": {"id": str(m.id), "name": m.name, "kind": m.kind, "status": m.status},
              "position": s.queue_position, "job_id": str(j.id), "job_number": j.number, "job_status": j.status,
              "step": s.kind, "step_label": STEP_FI[s.kind], "step_status": s.status,
              "estimated_minutes": s.estimated_minutes, "estimate_basis": s.estimate_basis} for s, j, m in rows]
    sums: dict[str, int] = {}
    for it in items:
        sums[it["machine"]["id"]] = sums.get(it["machine"]["id"], 0) + (it["estimated_minutes"] or 0)
    return {"items": items, "estimated_minutes_by_machine": sums, "estimate_basis": ESTIMATE_BASIS,
            "note": "Kestot ovat luonnossääntöihin perustuvia simulaatioarvioita (ei koneen eikä valmistajan tietoja)."}, total


# ------------------------------------------------------------------ QR-skannaus

def label_json(l: ProductionLabel, *, with_url: bool = True) -> dict[str, Any]:
    out = {"id": str(l.id), "log_id": l.log_id, "number": l.number, "floor_id": l.floor_id, "wall_id": l.wall_id,
           "course": l.course, "assembly_order": l.assembly_order, "profile_id": l.profile_id,
           "length_mm": num(l.length_mm)}
    if with_url:
        out["token"] = l.token
        out["qr_url"] = qr_url(l.token)
    return out


def extract_token(code: str) -> str:
    """Hyväksyy joko pelkän tunnisteen tai QR-URL:n (`…/q/<token>`)."""
    code = code.strip()
    seg = code.rstrip("/").rsplit("/", 1)[-1].split("?", 1)[0]
    if not TOKEN_RE.fullmatch(seg):
        raise ApiError(422, "VALIDATION_ERROR", "Virheellinen QR-tunniste.")
    return seg


def unresolved_deviation(db: Session, label_id: uuid.UUID) -> Optional[QualityDeviation]:
    return db.scalar(select(QualityDeviation).where(QualityDeviation.label_id == label_id,
                                                    QualityDeviation.status != "resolved").limit(1))


def scan(db: Session, ctx: Ctx, code: str, step_kind: str, note: Optional[str]) -> dict[str, Any]:
    """Skannaus kirjaa hirren etenemisen vaiheessa. Idempotentti: sama (hirsi, vaihe) toistettuna → duplicate=true.
    Edellytykset: työ vapautettu ja ajantasainen; hirsi on skannattu kaikissa aiemmissa (ei-ohitetuissa) vaiheissa;
    hirrellä ei ole ratkaisematonta poikkeamaa; laadunvalvontavaihe vaatii kirjatun, ei-hylätyn tarkastuksen."""
    if step_kind not in STEP_KINDS:
        raise ApiError(422, "VALIDATION_ERROR", f"step on {' | '.join(STEP_KINDS)}.")
    token = extract_token(code)
    label = db.scalar(select(ProductionLabel).where(ProductionLabel.token == token,
                                                    ProductionLabel.organization_id == ctx.org_id))
    if label is None:
        raise not_found("Hirren tunnistetta")
    job = db.scalar(select(ProductionJob).where(ProductionJob.id == label.job_id).with_for_update().execution_options(populate_existing=True))
    _require_active(db, job)
    step = load_step(db, job, step_kind, lock=True)
    if step.status == "skipped":
        raise ApiError(409, "STEP_SKIPPED", "Vaihe on ohitettu.")
    exists = db.scalar(select(ProductionScan.id).where(ProductionScan.label_id == label.id,
                                                       ProductionScan.step_kind == step_kind))
    total = label_total(db, job.id)
    counts = scan_counts(db, job.id)

    def resp(duplicate: bool) -> dict[str, Any]:
        return {"duplicate": duplicate, "label": label_json(label, with_url=False), "step": step_kind,
                "step_status": step.status, "progress": {"done": counts.get(step_kind, 0), "total": total},
                "job": {"id": str(job.id), "number": job.number, "status": job.status}}

    if exists is not None:
        return resp(True)
    steps = steps_of(db, [job.id])[job.id]
    prior = [s.kind for s in steps if s.seq < step.seq and s.status != "skipped"]
    if prior:
        have = {k for (k,) in db.execute(select(ProductionScan.step_kind).where(ProductionScan.label_id == label.id))}
        missing = [k for k in prior if k not in have]
        if missing:
            raise ApiError(409, "PREVIOUS_STEP_MISSING", "Hirttä ei ole skannattu edellisissä vaiheissa.",
                           details={"missing_steps": missing, "log_number": label.number})
    dev = unresolved_deviation(db, label.id)
    if dev is not None:
        raise ApiError(409, "OPEN_DEVIATION", "Hirrellä on ratkaisematon laatupoikkeama.",
                       details={"deviation_id": str(dev.id), "status": dev.status, "log_number": label.number})
    flags: dict[str, Any] = {}
    if step_kind == "quality":
        insp = db.scalar(select(QualityInspection).where(QualityInspection.label_id == label.id,
                                                         QualityInspection.step_kind == "quality")
                         .order_by(QualityInspection.created_at.desc()).limit(1))
        if insp is None or insp.status in ("failed", "incomplete"):
            raise ApiError(409, "INSPECTION_REQUIRED", "Laadunvalvonta vaatii kirjatun hyväksytyn tarkastuksen hirrelle.",
                           details={"log_number": label.number, "latest_status": insp.status if insp else None})
        flags["tolerance_missing"] = insp.status == "tolerance_missing"
    sp = db.begin_nested()
    try:
        db.add(ProductionScan(job_id=job.id, organization_id=ctx.org_id, label_id=label.id, step_kind=step_kind,
                              user_id=ctx.user_id))
        db.flush()
        sp.commit()
    except IntegrityError:
        sp.rollback()
        return resp(True)
    _begin(db, ctx, job, step)
    counts[step_kind] = counts.get(step_kind, 0) + 1
    job_event(db, ctx, job, "scan", "scan", step=step_kind, note=note,
              data={"log_number": label.number, "label_id": str(label.id), **flags})
    audit(db, ctx, "production.scan", "production_label", str(label.id),
          {"job": job.number, "step": step_kind, "log_number": label.number, **flags})
    if counts[step_kind] >= total:
        _finish(db, ctx, job, step, auto=True)
    return resp(False)


def job_events(db: Session, job: ProductionJob, limit: int, offset: int):
    total = db.scalar(select(func.count()).select_from(ProductionEvent).where(ProductionEvent.job_id == job.id)) or 0
    rows = db.scalars(select(ProductionEvent).where(ProductionEvent.job_id == job.id)
                      .order_by(ProductionEvent.created_at.desc(), ProductionEvent.id).limit(limit).offset(offset)).all()
    return [{"id": str(e.id), "kind": e.kind, "action": e.action, "from_status": e.from_status, "to_status": e.to_status,
             "step": e.step_kind, "note": e.note, "data": e.data, "user_id": str(e.user_id) if e.user_id else None,
             "created_at": iso(e.created_at)} for e in rows], total
