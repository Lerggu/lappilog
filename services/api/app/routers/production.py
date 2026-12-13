"""Teollinen valmistus (vaihe 4), ydin: koneprofiilit, hyväksynnät, validointi, tuotantotyöt, vaiheet, jonot, skannaus.
Ks. docs/PRODUCTION.md ja docs/API.md "Vaihe 4". Roolit: luku/skannaus/laaduntarkastus = valmistajan owner/designer/production;
muokkaus = owner/designer; vapautus, hyväksynnät, peruutus = owner. Ei ulkoisia lähetyksiä."""
from __future__ import annotations

import uuid
from datetime import date
from typing import Annotated, Literal, Optional

from fastapi import APIRouter, Body, Depends, Query, Response
from logengine.model import MachiningKind
from pydantic import Field, StringConstraints, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..auth import (Ctx, require_manufacturer_editor, require_manufacturer_owner, require_production_staff)
from ..db import get_db
from ..db.models import MachineProfile, ProductionLabel
from ..services import production as prod
from ..services import projects as psvc
from ..services import sales as ss
from ..validation import In
from sqlalchemy import func

router = APIRouter(prefix="/api/production", tags=["production"])

Limit = Query(50, ge=1, le=200)
Offset = Query(0, ge=0, le=100_000)
Note = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)]
StepKind = Literal["cutting", "planing", "machining", "quality", "packing", "loading"]
MM = Annotated[float, Field(gt=0, le=100_000)]


def _total(response: Response, n: int) -> None:
    response.headers["X-Total-Count"] = str(n)


# ------------------------------------------------------------------ koneprofiilit

class MachineIn(In):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
    kind: Literal["saw", "planer", "joinery_cnc", "packing", "other"]
    max_length_mm: Optional[MM] = None
    max_width_mm: Optional[MM] = None
    max_height_mm: Optional[MM] = None
    supported_operations: list[str] = Field(default_factory=list, max_length=30)

    @field_validator("supported_operations")
    @classmethod
    def _ops(cls, v):
        bad = [o for o in v if o not in MachiningKind._value2member_map_]
        if bad:
            raise ValueError(f"tuntemattomia työstöjä: {', '.join(bad)}")
        return v


class MachinePatch(In):
    name: Optional[Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]] = None
    kind: Optional[Literal["saw", "planer", "joinery_cnc", "packing", "other"]] = None
    max_length_mm: Optional[MM] = None
    max_width_mm: Optional[MM] = None
    max_height_mm: Optional[MM] = None
    supported_operations: Optional[list[str]] = Field(None, max_length=30)
    active: Optional[bool] = None
    status: Optional[Literal["unverified", "verified"]] = Field(None, description="verified vaatii omistajan ja verification_source")
    verification_source: Optional[Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=500)]] = None

    @field_validator("supported_operations")
    @classmethod
    def _ops(cls, v):
        return MachineIn._ops(v) if v is not None else v


@router.get("/machines")
def list_machines(response: Response, active: Optional[bool] = None, limit: int = Limit, offset: int = Offset,
                  ctx: Ctx = Depends(require_production_staff), db: Session = Depends(get_db)):
    cond = [MachineProfile.organization_id == ctx.org_id]
    if active is not None:
        cond.append(MachineProfile.active == active)
    _total(response, db.scalar(select(func.count()).select_from(MachineProfile).where(*cond)) or 0)
    rows = db.scalars(select(MachineProfile).where(*cond).order_by(MachineProfile.name, MachineProfile.id)
                      .limit(limit).offset(offset)).all()
    return [prod.machine_json(m) for m in rows]


@router.post("/machines", status_code=201)
def create_machine(body: MachineIn, ctx: Ctx = Depends(require_manufacturer_editor), db: Session = Depends(get_db)):
    """Yleinen koneprofiili (ei konekohtaista adapteria). Luodaan aina tilassa `unverified`."""
    m = prod.create_machine(db, ctx, body.model_dump())
    db.commit()
    return prod.machine_json(m)


@router.get("/machines/{machine_id}")
def get_machine(machine_id: str, ctx: Ctx = Depends(require_production_staff), db: Session = Depends(get_db)):
    return prod.machine_json(prod.load_machine(db, ctx, machine_id))


@router.patch("/machines/{machine_id}")
def patch_machine(machine_id: str, body: MachinePatch, ctx: Ctx = Depends(require_manufacturer_editor),
                  db: Session = Depends(get_db)):
    """Teknisten rajojen muutos palauttaa koneen `unverified`-tilaan. `status: verified` vaatii omistajan + lähteen."""
    m = prod.load_machine(db, ctx, machine_id, lock=True)
    prod.update_machine(db, ctx, m, {k: getattr(body, k) for k in body.model_fields_set})
    db.commit()
    return prod.machine_json(m)


# ------------------------------------------------------------------ hyväksynnät ja validointi (§14)

class ApprovalIn(In):
    kind: Literal["structural", "manufacturing"]
    approver_name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=200)]
    qualification: Optional[Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]] = Field(
        None, description="Rakennesuunnittelijan pätevyys (pakollinen kind=structural)")
    note: Optional[Note] = None


class RevokeIn(In):
    reason: Optional[Note] = None


@router.post("/projects/{project_id}/approvals", status_code=201)
def create_approval(project_id: str, body: ApprovalIn, ctx: Ctx = Depends(require_manufacturer_owner),
                    db: Session = Depends(get_db)):
    """Kirjaa hyväksynnän projektin NYKYISELLE versiolle (omistaja kirjaa; AI ei hyväksy). Muutos mitätöi."""
    p = psvc.get_project(db, ctx, project_id, for_update=True)
    a = prod.create_approval(db, ctx, p, body.kind, body.approver_name, body.qualification, body.note)
    db.commit()
    return prod.approval_json(a, psvc.version_row(db, p).spec_hash)


@router.get("/projects/{project_id}/approvals")
def list_approvals(project_id: str, response: Response, limit: int = Limit, offset: int = Offset,
                   ctx: Ctx = Depends(require_production_staff), db: Session = Depends(get_db)):
    from ..db.models import DesignApproval
    p = psvc.get_project(db, ctx, project_id)
    cur = psvc.version_row(db, p).spec_hash
    cond = (DesignApproval.project_id == p.id, DesignApproval.organization_id == ctx.org_id)
    _total(response, db.scalar(select(func.count()).select_from(DesignApproval).where(*cond)) or 0)
    rows = db.scalars(select(DesignApproval).where(*cond).order_by(DesignApproval.approved_at.desc(), DesignApproval.id)
                      .limit(limit).offset(offset)).all()
    return [prod.approval_json(a, cur) for a in rows]


@router.post("/approvals/{approval_id}/revoke")
def revoke_approval(approval_id: str, body: RevokeIn = Body(default_factory=RevokeIn),
                    ctx: Ctx = Depends(require_manufacturer_owner), db: Session = Depends(get_db)):
    a = prod.revoke_approval(db, ctx, approval_id, body.reason)
    db.commit()
    return prod.approval_json(a)


class ValidationIn(In):
    machine_profile_id: Optional[uuid.UUID] = None


class ValidationApproveIn(In):
    confirm_manual_checks: bool = Field(False, description="Käsin tehtävien tarkistusten (esim. törmäykset) kuittaus")


@router.post("/projects/{project_id}/validations", status_code=201)
def run_validation(project_id: str, body: ValidationIn = Body(default_factory=ValidationIn),
                   ctx: Ctx = Depends(require_manufacturer_editor), db: Session = Depends(get_db)):
    """Ajaa deterministisen valmistusvalidoinnin nykyiselle versiolle (mitat, toleranssit, työstöt, koneen rajat, törmäykset).
    Tulos `passed` vaatii vielä ihmisen hyväksynnän (`/validations/{id}/approve`)."""
    p = psvc.get_project(db, ctx, project_id)
    v = prod.run_validation(db, ctx, p, body.machine_profile_id)
    db.commit()
    return prod.validation_json(v, psvc.version_row(db, p).spec_hash)


@router.get("/projects/{project_id}/validations")
def list_validations(project_id: str, response: Response, limit: int = Limit, offset: int = Offset,
                     ctx: Ctx = Depends(require_production_staff), db: Session = Depends(get_db)):
    from ..db.models import ProductionValidation
    p = psvc.get_project(db, ctx, project_id)
    cur = psvc.version_row(db, p).spec_hash
    cond = (ProductionValidation.project_id == p.id, ProductionValidation.organization_id == ctx.org_id)
    _total(response, db.scalar(select(func.count()).select_from(ProductionValidation).where(*cond)) or 0)
    rows = db.scalars(select(ProductionValidation).where(*cond).order_by(ProductionValidation.created_at.desc(),
                                                                         ProductionValidation.id).limit(limit).offset(offset)).all()
    return [prod.validation_json(v, cur) for v in rows]


@router.post("/validations/{validation_id}/approve")
def approve_validation(validation_id: str, body: ValidationApproveIn = Body(default_factory=ValidationApproveIn),
                       ctx: Ctx = Depends(require_manufacturer_owner), db: Session = Depends(get_db)):
    v = prod.approve_validation(db, ctx, validation_id, body.confirm_manual_checks)
    db.commit()
    cur = psvc.version_row(db, psvc.get_project(db, ctx, str(v.project_id))).spec_hash
    return prod.validation_json(v, cur)


# ------------------------------------------------------------------ tuotantotyöt

class JobIn(In):
    order_id: uuid.UUID
    note: Optional[Note] = None
    planned_start: Optional[date] = None
    species: Optional[Literal["pine", "spruce", "any"]] = Field(
        None, description="Pintapuulaji (rajaa varastoerät); 'any' = mikä tahansa. Pakollinen vapautukseen (SPECIES_MISSING)")


class JobNoteIn(In):
    note: Optional[Note] = None


class JobReleaseIn(JobNoteIn):
    species: Optional[Literal["pine", "spruce", "any"]] = Field(None, description="Asettaa/muuttaa työn puulajin ennen porttia")


class JobCompleteIn(JobNoteIn):
    acknowledge_missing_tolerances: bool = Field(
        False, description="Kuittaus, kun toleranssit puuttuvat/vahvistamatta (SEC-039); kirjataan auditiin")


@router.post("/jobs", status_code=201)
def create_job(body: JobIn, ctx: Ctx = Depends(require_manufacturer_editor), db: Session = Depends(get_db)):
    """Luo tuotantotyön tilauksesta LUONNOKSENA (+ vaiheet ja QR-tarrat). Vapautus (`/release`) on portin takana."""
    o0 = ss.load_order(db, ctx, str(body.order_id))
    psvc.get_project(db, ctx, str(o0.project_id), for_update=True)
    o = ss.load_order(db, ctx, str(body.order_id), lock=True)
    j = prod.create_job(db, ctx, o, body.note, body.planned_start, body.species)
    db.commit()
    return prod.job_detail(db, j)


@router.get("/jobs")
def list_jobs(response: Response, status: Optional[Literal["draft", "released", "in_progress", "on_hold", "completed", "cancelled"]] = None,
              order_id: Optional[uuid.UUID] = None, limit: int = Limit, offset: int = Offset,
              ctx: Ctx = Depends(require_production_staff), db: Session = Depends(get_db)):
    rows, total = prod.list_jobs(db, ctx, status, order_id, limit, offset)
    _total(response, total)
    return rows


@router.get("/jobs/{job_id}")
def get_job(job_id: str, ctx: Ctx = Depends(require_production_staff), db: Session = Depends(get_db)):
    return prod.job_detail(db, prod.load_job(db, ctx, job_id))


def _job_act(action: str, job_id: str, note: Optional[str], ctx: Ctx, db: Session, extra: Optional[dict] = None):
    j0 = prod.load_job(db, ctx, job_id)
    psvc.get_project(db, ctx, str(j0.project_id), for_update=True)       # lukitusjärjestys: projekti → tilaus → työ
    # BUG-044: lukitseva lataus päivittää jo ladatun olion (populate_existing) → tila luetaan lukituksen jälkeen
    j = prod.load_job(db, ctx, job_id, lock=True)
    prod.job_transition(db, ctx, j, action, note, extra)
    db.commit()
    return prod.job_detail(db, j)


@router.post("/jobs/{job_id}/release")
def release_job(job_id: str, body: JobReleaseIn = Body(default_factory=JobReleaseIn),
                ctx: Ctx = Depends(require_manufacturer_owner), db: Session = Depends(get_db)):
    """draft | on_hold → released (vain owner). Portti: tilaus vahvistettu, malli ei production_blocked, validointi
    hyväksytty, rakennesuunnittelijan + valmistusteknisen hyväksyntä voimassa, tarjous hyväksytty, ei muutoksia.
    Muuten 409 `PRODUCTION_BLOCKED` (jos malli estää) tai `RELEASE_BLOCKED`, `details.reasons[]` (mm. `SPECIES_MISSING`,
    `VALIDATION_MACHINE_CHANGED`). Ei ohitettavissa."""
    return _job_act("release", job_id, body.note, ctx, db, {"species": body.species})


@router.post("/jobs/{job_id}/hold")
def hold_job(job_id: str, body: JobNoteIn, ctx: Ctx = Depends(require_manufacturer_owner), db: Session = Depends(get_db)):
    return _job_act("hold", job_id, body.note, ctx, db)


@router.post("/jobs/{job_id}/complete")
def complete_job(job_id: str, body: JobCompleteIn = Body(default_factory=JobCompleteIn),
                 ctx: Ctx = Depends(require_manufacturer_owner), db: Session = Depends(get_db)):
    """in_progress → completed. Kun toleranssit puuttuvat/vahvistamatta: 409 `TOLERANCES_UNACKNOWLEDGED`, ellei
    `acknowledge_missing_tolerances=true` (kirjataan auditiin ja työn tapahtumalokiin)."""
    return _job_act("complete", job_id, body.note, ctx, db, {"acknowledge_missing_tolerances": body.acknowledge_missing_tolerances})


@router.post("/jobs/{job_id}/cancel")
def cancel_job(job_id: str, body: JobNoteIn, ctx: Ctx = Depends(require_manufacturer_owner), db: Session = Depends(get_db)):
    """Peruutus (syy pakollinen); varastovaraukset puretaan."""
    return _job_act("cancel", job_id, body.note, ctx, db)


@router.get("/jobs/{job_id}/events")
def job_events(job_id: str, response: Response, limit: int = Limit, offset: int = Offset,
               ctx: Ctx = Depends(require_production_staff), db: Session = Depends(get_db)):
    rows, total = prod.job_events(db, prod.load_job(db, ctx, job_id), limit, offset)
    _total(response, total)
    return rows


class ManufacturingFilesIn(In):
    format: Literal["btlx", "dxf", "step", "ifc", "cnc"]


@router.post("/jobs/{job_id}/manufacturing-files")
def manufacturing_files(job_id: str, body: ManufacturingFilesIn, ctx: Ctx = Depends(require_manufacturer_owner),
                        db: Session = Depends(get_db)):
    """Valmistustiedostojen (CNC/BTLx/DXF/STEP/IFC) vienti. Estyy samalla portilla kuin vapautus (409); kun portti on
    auki, vastaus on 501 `NOT_IMPLEMENTED`, koska konekohtaisia adaptereita ei ole (§9). Ei koskaan palauta tiedostoa."""
    j = prod.load_job(db, ctx, job_id)
    prod.refuse_manufacturing_files(db, ctx, j, body.format)


# ------------------------------------------------------------------ vaiheet ja jonot

class AssignIn(In):
    machine_profile_id: Optional[uuid.UUID] = Field(None, description="null = poista jonosta")
    position: Optional[int] = Field(None, ge=1, le=100_000)


class SkipIn(In):
    note: Note


@router.post("/jobs/{job_id}/steps/{kind}/start")
def start_step(job_id: str, kind: StepKind, ctx: Ctx = Depends(require_production_staff), db: Session = Depends(get_db)):
    j = prod.load_job(db, ctx, job_id, lock=True)
    prod.start_step(db, ctx, j, kind)
    db.commit()
    return prod.job_detail(db, j)


@router.post("/jobs/{job_id}/steps/{kind}/finish")
def finish_step(job_id: str, kind: StepKind, ctx: Ctx = Depends(require_production_staff), db: Session = Depends(get_db)):
    """Vaihe valmiiksi: vaatii, että kaikki hirret on skannattu vaiheessa (muuten 409 INCOMPLETE)."""
    j = prod.load_job(db, ctx, job_id, lock=True)
    prod.finish_step(db, ctx, j, kind)
    db.commit()
    return prod.job_detail(db, j)


@router.post("/jobs/{job_id}/steps/{kind}/skip")
def skip_step(job_id: str, kind: StepKind, body: SkipIn, ctx: Ctx = Depends(require_manufacturer_editor),
              db: Session = Depends(get_db)):
    """Ohitus vain vaiheille planing/machining, syy pakollinen."""
    j = prod.load_job(db, ctx, job_id, lock=True)
    prod.skip_step(db, ctx, j, kind, body.note)
    db.commit()
    return prod.job_detail(db, j)


@router.post("/jobs/{job_id}/steps/{kind}/assign")
def assign_step(job_id: str, kind: StepKind, body: AssignIn, ctx: Ctx = Depends(require_manufacturer_editor),
                db: Session = Depends(get_db)):
    """Asettaa vaiheen koneen jonoon (position oletuksena jonon loppu; null poistaa jonosta)."""
    j = prod.load_job(db, ctx, job_id, lock=True)
    prod.assign_machine(db, ctx, j, kind, body.machine_profile_id, body.position)
    db.commit()
    return prod.job_detail(db, j)


@router.get("/queues")
def queues(response: Response, machine_id: Optional[uuid.UUID] = None, limit: int = Limit, offset: int = Offset,
           ctx: Ctx = Depends(require_production_staff), db: Session = Depends(get_db)):
    """Konejonot (vapautetut/käynnissä/pysäytetyt työt). Kestot ovat simulated-luonnosarvioita."""
    out, total = prod.queue(db, ctx, machine_id, limit, offset)
    _total(response, total)
    return out


# ------------------------------------------------------------------ QR: tarrat ja skannaus

class ScanIn(In):
    code: Annotated[str, StringConstraints(strip_whitespace=True, min_length=8, max_length=300)] = Field(
        description="QR-sisältö (URL `…/q/<token>`) tai pelkkä tunniste")
    step: StepKind
    note: Optional[Note] = None


@router.post("/scan")
def scan(body: ScanIn, ctx: Ctx = Depends(require_production_staff), db: Session = Depends(get_db)):
    """Kirjaa hirren etenemisen vaiheessa. Idempotentti (toisto → `duplicate: true`). Virheet: 404 (tuntematon tunniste),
    409 `JOB_NOT_ACTIVE | STALE | PREVIOUS_STEP_MISSING | OPEN_DEVIATION | INSPECTION_REQUIRED | STEP_SKIPPED`."""
    r = prod.scan(db, ctx, body.code, body.step, body.note)
    db.commit()
    return r


@router.get("/jobs/{job_id}/labels")
def list_labels(job_id: str, response: Response, limit: int = Query(200, ge=1, le=500), offset: int = Offset,
                ctx: Ctx = Depends(require_production_staff), db: Session = Depends(get_db)):
    j = prod.load_job(db, ctx, job_id)
    _total(response, prod.label_total(db, j.id))
    rows = db.scalars(select(ProductionLabel).where(ProductionLabel.job_id == j.id)
                      .order_by(ProductionLabel.assembly_order, ProductionLabel.number).limit(limit).offset(offset)).all()
    return [prod.label_json(l) for l in rows]
