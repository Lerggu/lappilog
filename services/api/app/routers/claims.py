"""Reklamaatiot (vaihe 4): valmistajan käsittely ja asiakasportaalin ilmoitus. Ks. docs/API.md "Vaihe 4"."""
from __future__ import annotations

import uuid
from typing import Annotated, Literal, Optional

from fastapi import APIRouter, Body, Depends, Query, Response
from pydantic import Field, StringConstraints
from sqlalchemy.orm import Session

from ..auth import Ctx, get_ctx, require_manufacturer_editor
from ..db import get_db
from ..errors import forbidden
from ..services import claims as cl
from ..services import portal as ps
from ..services import sales as ss
from ..validation import In

router = APIRouter(tags=["claims"])

Limit = Query(50, ge=1, le=200)
Offset = Query(0, ge=0, le=100_000)
Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=2000)]


class ClaimIn(In):
    description: Text
    shipment_id: Optional[uuid.UUID] = None
    log_number: Optional[int] = Field(None, ge=1, le=1_000_000, description="Hirren numero tarrasta")


class StaffClaimIn(ClaimIn):
    order_id: uuid.UUID
    internal_notes: Optional[Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]] = None


class ClaimActionIn(In):
    note: Optional[Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]] = Field(
        None, description="NÄKYY asiakkaalle (ratkaisu/hylkäyksen perustelu)")
    internal_notes: Optional[Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]] = None


@router.post("/api/portal/orders/{order_id}/claims", status_code=201)
def portal_create_claim(order_id: str, body: ClaimIn, ctx: Ctx = Depends(get_ctx), db: Session = Depends(get_db)):
    """Asiakas tekee reklamaation OMALLE tilaukselleen (customer_org_id; muuten 404). Rooli customer/owner/designer (ei viewer).
    Tilauksen oltava toimitettu tai jokin toimitus lähetetty/toimitettu (409 NOT_DELIVERED)."""
    if ctx.is_manufacturer or ctx.is_reseller:
        raise forbidden("Reklamaation tekee asiakas portaalista; valmistaja käyttää POST /api/claims.")
    if ctx.role not in ps.WRITE_ROLES:
        raise forbidden("Katselijan rooli ei voi tehdä reklamaatiota.")
    o = ss.load_order_for_viewer(db, ctx, order_id)
    c = cl.create_claim(db, ctx, o, description=body.description, shipment_id=body.shipment_id, log_number=body.log_number,
                        internal_notes=None, via="customer")
    db.commit()
    return cl.claim_detail(db, ctx, c)


@router.post("/api/claims", status_code=201)
def staff_create_claim(body: StaffClaimIn, ctx: Ctx = Depends(require_manufacturer_editor), db: Session = Depends(get_db)):
    o = ss.load_order(db, ctx, str(body.order_id))
    c = cl.create_claim(db, ctx, o, description=body.description, shipment_id=body.shipment_id, log_number=body.log_number,
                        internal_notes=body.internal_notes, via="staff")
    db.commit()
    return cl.claim_detail(db, ctx, c)


@router.get("/api/claims")
def list_claims(response: Response, status: Optional[Literal["open", "in_progress", "resolved", "rejected"]] = None,
                order_id: Optional[uuid.UUID] = None, limit: int = Limit, offset: int = Offset,
                ctx: Ctx = Depends(get_ctx), db: Session = Depends(get_db)):
    """Valmistaja: kaikki reklamaatiot (internal: + internal_notes). Asiakas: oman organisaationsa (customer). Jälleenmyyjä: tyhjä."""
    rows, total = cl.list_claims(db, ctx, status, order_id, limit, offset)
    response.headers["X-Total-Count"] = str(total)
    return rows


@router.get("/api/claims/{claim_id}")
def get_claim(claim_id: str, ctx: Ctx = Depends(get_ctx), db: Session = Depends(get_db)):
    return cl.claim_detail(db, ctx, cl.load_claim(db, ctx, claim_id))


def _act(action: str, claim_id: str, body: ClaimActionIn, ctx: Ctx, db: Session):
    c = cl.load_claim(db, ctx, claim_id, lock=True)
    cl.claim_transition(db, ctx, c, action, body.note, body.internal_notes)
    db.commit()
    return cl.claim_detail(db, ctx, c)


@router.post("/api/claims/{claim_id}/start")
def start_claim(claim_id: str, body: ClaimActionIn = Body(default_factory=ClaimActionIn),
                ctx: Ctx = Depends(require_manufacturer_editor), db: Session = Depends(get_db)):
    """open → in_progress."""
    return _act("start", claim_id, body, ctx, db)


@router.post("/api/claims/{claim_id}/resolve")
def resolve_claim(claim_id: str, body: ClaimActionIn, ctx: Ctx = Depends(require_manufacturer_editor),
                  db: Session = Depends(get_db)):
    """open | in_progress → resolved (note pakollinen, näkyy asiakkaalle)."""
    return _act("resolve", claim_id, body, ctx, db)


@router.post("/api/claims/{claim_id}/reject")
def reject_claim(claim_id: str, body: ClaimActionIn, ctx: Ctx = Depends(require_manufacturer_editor),
                 db: Session = Depends(get_db)):
    """open | in_progress → rejected (note pakollinen, näkyy asiakkaalle)."""
    return _act("reject", claim_id, body, ctx, db)
