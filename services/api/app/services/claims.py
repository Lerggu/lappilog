"""Reklamaatiot (vaihe 4): tilaus / toimitus / hirsi. Asiakas tekee portaalista vain omalle tilaukselleen (D-011, BUG-023:
`customer_org_id`). Asiakas näkee tilan, kuvauksen, ratkaisuviestin ja tapahtumahistorian – ei sisäisiä huomautuksia.

Tilakone: open → in_progress → resolved | rejected; open → resolved | rejected (suora päätös). Päätös on aina ihmisen.
"""
from __future__ import annotations

import uuid
from typing import Any, Optional

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..auth import Ctx
from ..db.models import Claim, ClaimEvent, Order, ProductionJob, ProductionLabel, ProjectVersion, Shipment
from ..errors import ApiError, not_found
from . import engine as eng
from . import production as prod
from . import projects as psvc
from . import sales as ss
from .audit import audit

CLAIM_STATUS_FI = {"open": "avoin", "in_progress": "käsittelyssä", "resolved": "ratkaistu", "rejected": "hylätty"}
CLAIM_TRANSITIONS = {"start": (("open",), "in_progress"), "resolve": (("open", "in_progress"), "resolved"),
                     "reject": (("open", "in_progress"), "rejected")}
MAX_CLAIMS_PER_ORDER = 50


def claim_json(c: Claim, variant: str, order_number: Optional[str] = None, events: Optional[list[ClaimEvent]] = None) -> dict[str, Any]:
    out = {"id": str(c.id), "number": c.number, "order_id": str(c.order_id), "order_number": order_number,
           "shipment_id": str(c.shipment_id) if c.shipment_id else None, "log_number": c.log_number,
           "description": c.description, "status": c.status, "status_label": CLAIM_STATUS_FI[c.status],
           "resolution": c.resolution, "created_at": prod.iso(c.created_at), "updated_at": prod.iso(c.updated_at),
           "resolved_at": prod.iso(c.resolved_at)}
    if events is not None:
        out["events"] = [{"id": str(e.id), "from_status": e.from_status, "to_status": e.to_status, "note": e.note,
                          "created_at": prod.iso(e.created_at)} for e in events]
    if variant == "internal":
        out.update(internal_notes=c.internal_notes, customer_org_id=str(c.customer_org_id) if c.customer_org_id else None,
                   filed_via=c.filed_via)
    return out


def _events(db: Session, c: Claim) -> list[ClaimEvent]:
    return list(db.scalars(select(ClaimEvent).where(ClaimEvent.claim_id == c.id).order_by(ClaimEvent.created_at, ClaimEvent.id).limit(200)))


def _validate_refs(db: Session, order: Order, shipment_id: Optional[uuid.UUID], log_number: Optional[int]) -> None:
    if shipment_id is not None and db.scalar(select(Shipment.id).where(Shipment.id == shipment_id,
                                                                       Shipment.order_id == order.id)) is None:
        raise not_found("Toimitusta")
    if log_number is not None and not _log_in_order_model(db, order, log_number):
        # BUG-043: hirsinumeron on oltava tilauksen mallissa (tuotantotyön tarrat tai tilatun version malli)
        raise ApiError(422, "VALIDATION_ERROR", f"Hirttä numero {log_number} ei ole tilauksen mallissa.",
                       details={"log_number": log_number})


def _log_in_order_model(db: Session, order: Order, number: int) -> bool:
    job_id = db.scalar(select(ProductionJob.id).where(ProductionJob.order_id == order.id, ProductionJob.status != "cancelled")
                       .order_by(ProductionJob.created_at.desc()).limit(1))
    if job_id is not None:
        return db.scalar(select(ProductionLabel.id).where(ProductionLabel.job_id == job_id,
                                                          ProductionLabel.number == number).limit(1)) is not None
    pv = db.scalar(select(ProjectVersion).where(ProjectVersion.project_id == order.project_id,
                                                ProjectVersion.version == order.version))
    if pv is None:
        return False
    return any(l.number == number for l in eng.model_for(psvc.spec_of(pv)).logs)


def create_claim(db: Session, ctx: Ctx, order: Order, *, description: str, shipment_id: Optional[uuid.UUID],
                 log_number: Optional[int], internal_notes: Optional[str], via: str) -> Claim:
    """`ctx` = tekijä; reklamaatio kuuluu valmistajalle (organization_id) ja tilauksen asiakkaalle (customer_org_id)."""
    if order.status in ("draft", "cancelled"):
        raise ApiError(409, "INVALID_STATE", f"Reklamaatiota ei voi tehdä tilauksesta tilassa '{order.status}'.",
                       details={"status": order.status})
    _validate_refs(db, order, shipment_id, log_number)
    if via == "customer":
        delivered = order.status in ("delivered", "completed") or db.scalar(select(Shipment.id).where(
            Shipment.order_id == order.id, Shipment.status.in_(("dispatched", "delivered"))).limit(1)) is not None
        if not delivered:
            raise ApiError(409, "NOT_DELIVERED", "Reklamaation voi tehdä, kun tilaus tai jokin toimitus on lähetetty/toimitettu.")
    n = db.scalar(select(func.count()).select_from(Claim).where(Claim.order_id == order.id)) or 0
    if n >= MAX_CLAIMS_PER_ORDER:
        raise ApiError(409, "LIMIT", f"Tilauksella voi olla enintään {MAX_CLAIMS_PER_ORDER} reklamaatiota.")
    mctx = ss.manager_ctx(ctx, _org(db, order)) if via == "customer" else ctx
    c = psvc._insert_numbered(db, mctx, Claim, "REK", lambda number: Claim(
        organization_id=order.organization_id, number=number, order_id=order.id, shipment_id=shipment_id,
        log_number=log_number, customer_org_id=order.customer_org_id, description=description, status="open",
        internal_notes=internal_notes, filed_via=via, created_by=ctx.user_id, updated_at=prod.now()))
    db.add(ClaimEvent(claim_id=c.id, from_status=None, to_status="open", user_id=ctx.user_id))
    audit(db, mctx, "claim.create", "claim", str(c.id),
          {"number": c.number, "order_id": str(order.id), "via": via, "actor_org_id": str(ctx.org_id),
           "log_number": log_number, "shipment_id": str(shipment_id) if shipment_id else None})
    return c


def _org(db: Session, order: Order):
    from ..db.models import Organization
    return db.get(Organization, order.organization_id)


def load_claim(db: Session, ctx: Ctx, claim_id: str, *, lock: bool = False) -> Claim:
    """Valmistajan näkymä (omat reklamaatiot) tai asiakkaan (customer_org_id = ctx.org_id); muu → 404."""
    try:
        cid = uuid.UUID(str(claim_id))
    except ValueError:
        raise not_found("Reklamaatiota") from None
    stmt = select(Claim).where(Claim.id == cid)
    stmt = stmt.where(Claim.organization_id == ctx.org_id) if ctx.is_manufacturer else stmt.where(Claim.customer_org_id == ctx.org_id)
    if lock:
        stmt = stmt.with_for_update().execution_options(populate_existing=True)
    c = db.scalar(stmt)
    if c is None or (not ctx.is_manufacturer and ctx.is_reseller):
        raise not_found("Reklamaatiota")
    return c


def claim_detail(db: Session, ctx: Ctx, c: Claim) -> dict[str, Any]:
    num = db.scalar(select(Order.number).where(Order.id == c.order_id))
    return claim_json(c, "internal" if ctx.can_see_internal else "customer", num, _events(db, c))


def list_claims(db: Session, ctx: Ctx, status: Optional[str], order_id: Optional[uuid.UUID], limit: int, offset: int):
    if ctx.is_manufacturer:
        cond = [Claim.organization_id == ctx.org_id]
    elif ctx.is_reseller:
        return [], 0
    else:
        cond = [Claim.customer_org_id == ctx.org_id]
    if status:
        cond.append(Claim.status == status)
    if order_id:
        cond.append(Claim.order_id == order_id)
    total = db.scalar(select(func.count()).select_from(Claim).where(*cond)) or 0
    rows = db.execute(select(Claim, Order.number).join(Order, Order.id == Claim.order_id).where(*cond)
                      .order_by(Claim.created_at.desc(), Claim.id).limit(limit).offset(offset)).all()
    variant = "internal" if ctx.can_see_internal else "customer"
    return [claim_json(c, variant, n) for c, n in rows], total


def claim_transition(db: Session, ctx: Ctx, c: Claim, action: str, note: Optional[str], internal_notes: Optional[str]) -> Claim:
    allowed, target = CLAIM_TRANSITIONS[action]
    if c.status not in allowed:
        raise prod.invalid(action, c.status, allowed)
    if action in ("resolve", "reject") and (note is None or len(note.strip()) < 3):
        raise ApiError(422, "VALIDATION_ERROR", "Päätöksen perustelu (note, vähintään 3 merkkiä; näkyy asiakkaalle) vaaditaan.")
    before, t = c.status, prod.now()
    c.status, c.updated_at = target, t
    if action in ("resolve", "reject"):
        c.resolution, c.resolved_at = note.strip(), t
    if internal_notes:
        c.internal_notes = internal_notes
    db.add(ClaimEvent(claim_id=c.id, from_status=before, to_status=target, note=note.strip() if note else None,
                      user_id=ctx.user_id))
    audit(db, ctx, f"claim.{action}", "claim", str(c.id), {"number": c.number, "from": before, "to": target})
    return c
