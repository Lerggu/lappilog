"""Myynti ja hankinta (vaihe 3), valmistajan/jälleenmyyjän/pyytäjän puoli: kutsut, jaot, kommentit, tarjouspyynnöt,
tilaukset, toimitukset, hankintaluonnoksen merkintä ja jälleenmyyjät. Ks. docs/PHASE3.md ja docs/API.md "Vaihe 3"."""
from __future__ import annotations

import uuid
from datetime import date, timedelta
from decimal import Decimal
from typing import Annotated, Any, Literal, Optional

from fastapi import APIRouter, Body, Depends, Query, Response
from pydantic import Field, StringConstraints, field_validator
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..auth import (Ctx, get_ctx, require_editor, require_manufacturer_editor, require_manufacturer_owner, require_owner)
from ..db import get_db
from ..db.models import Order, Organization, PortalInvitation, ProjectShare, PurchaseOrder, Quotation, QuoteRequest
from ..errors import ApiError, forbidden, not_found
from ..services import portal as ps
from ..services import projects as svc
from ..services import quotations as qs
from ..services import sales as ss
from ..services.audit import audit
from ..validation import In, check_address

router = APIRouter(tags=["sales"])

Limit = Query(50, ge=1, le=200)
Offset = Query(0, ge=0, le=100_000)
Note = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)]
Pct = Annotated[Decimal, Field(ge=0, le=100, max_digits=5, decimal_places=2)]


def _total(response: Response, n: int) -> None:
    response.headers["X-Total-Count"] = str(n)


# ------------------------------------------------------------------ kutsut

class InvitationIn(In):
    email: str = Field(min_length=3, max_length=320)
    name: Optional[Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]] = None
    purpose: Literal["customer", "reseller", "production"] = "customer"
    kind: Literal["individual", "organization"] = "individual"
    organization_name: Optional[Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]] = None
    project_id: Optional[uuid.UUID] = None
    customer_id: Optional[uuid.UUID] = None
    target_org_id: Optional[uuid.UUID] = Field(None, description="Olemassa oleva (itse kutsuttu) asiakasorganisaatio")
    commission_pct: Optional[Pct] = None
    expires_days: int = Field(ps.INVITE_DEFAULT_DAYS, ge=1, le=ps.INVITE_MAX_DAYS)


@router.post("/api/invitations", status_code=201)
def create_invitation(body: InvitationIn, ctx: Ctx = Depends(require_editor), db: Session = Depends(get_db)):
    """Kutsu asiakas (customer) tai jälleenmyyjä (reseller). Palauttaa kertakäyttöisen tokenin ja linkin VAIN tässä
    vastauksessa (kannassa on vain tiiviste). Sähköpostia ei lähetetä: kutsuja toimittaa linkin itse."""
    inv, token = ps.create_invitation(db, ctx, purpose=body.purpose, kind=body.kind, email=body.email, name=body.name,
                                      organization_name=body.organization_name, project_id=body.project_id,
                                      customer_id=body.customer_id, target_org_id=body.target_org_id,
                                      commission_pct=body.commission_pct, expires_days=body.expires_days)
    db.commit()
    return ps.invitation_json(inv, token=token)


@router.get("/api/invitations")
def list_invitations(response: Response, status: Optional[Literal["pending", "accepted", "expired", "revoked"]] = None,
                     limit: int = Limit, offset: int = Offset, ctx: Ctx = Depends(require_editor),
                     db: Session = Depends(get_db)):
    now = ps._now()
    cond = [PortalInvitation.organization_id == ctx.org_id]
    if status == "accepted":
        cond.append(PortalInvitation.accepted_at.is_not(None))
    elif status == "revoked":
        cond += [PortalInvitation.accepted_at.is_(None), PortalInvitation.revoked_at.is_not(None)]
    elif status == "expired":
        cond += [PortalInvitation.accepted_at.is_(None), PortalInvitation.revoked_at.is_(None),
                 PortalInvitation.expires_at <= now]
    elif status == "pending":
        cond += [PortalInvitation.accepted_at.is_(None), PortalInvitation.revoked_at.is_(None),
                 PortalInvitation.expires_at > now]
    _total(response, db.scalar(select(func.count()).select_from(PortalInvitation).where(*cond)) or 0)
    rows = db.scalars(select(PortalInvitation).where(*cond).order_by(PortalInvitation.created_at.desc(), PortalInvitation.id)
                      .limit(limit).offset(offset)).all()
    ver = ps.user_email_verified(db, {i.accepted_user_id for i in rows})
    return [ps.invitation_json(i, verified=ver) for i in rows]


@router.delete("/api/invitations/{invitation_id}")
def revoke_invitation(invitation_id: str, ctx: Ctx = Depends(require_editor), db: Session = Depends(get_db)):
    inv = ps.revoke_invitation(db, ctx, invitation_id)
    db.commit()
    return ps.invitation_json(inv)


# ------------------------------------------------------------------ jaot ja kommentit (henkilökunta)

class ShareIn(In):
    customer_org_id: uuid.UUID


@router.post("/api/projects/{project_id}/shares", status_code=201)
def share_project(project_id: str, body: ShareIn, ctx: Ctx = Depends(require_editor), db: Session = Depends(get_db)):
    """Jakaa projektin asiakasorganisaatiolle (roolilla customer). Kohde: oma, hyväksytyllä kutsulla luotu asiakasorganisaatio."""
    p = svc.get_project(db, ctx, project_id, for_update=True)
    sh = ps.share_project(db, ctx, p, body.customer_org_id)
    db.commit()
    return ps.share_json(sh, ps.org_names(db, {sh.customer_org_id}))


@router.get("/api/projects/{project_id}/shares")
def list_shares(project_id: str, response: Response, limit: int = Limit, offset: int = Offset,
                ctx: Ctx = Depends(require_editor), db: Session = Depends(get_db)):
    p = svc.get_project(db, ctx, project_id)
    cond = (ProjectShare.project_id == p.id, ProjectShare.owner_org_id == ctx.org_id,
            ProjectShare.revoked_at.is_(None))
    _total(response, db.scalar(select(func.count()).select_from(ProjectShare).where(*cond)) or 0)
    rows = db.scalars(select(ProjectShare).where(*cond).order_by(ProjectShare.created_at.desc(), ProjectShare.id)
                      .limit(limit).offset(offset)).all()
    names = ps.org_names(db, {r.customer_org_id for r in rows})
    ver = ps.org_email_verified(db, {r.customer_org_id for r in rows})
    return [ps.share_json(r, names, ver) for r in rows]


@router.delete("/api/projects/{project_id}/shares/{share_id}")
def revoke_share(project_id: str, share_id: str, ctx: Ctx = Depends(require_editor), db: Session = Depends(get_db)):
    p = svc.get_project(db, ctx, project_id, for_update=True)
    sh = ps.revoke_share(db, ctx, p, share_id)
    db.commit()
    return ps.share_json(sh, ps.org_names(db, {sh.customer_org_id}))


class CommentIn(In):
    body: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]
    customer_org_id: Optional[uuid.UUID] = Field(
        None, description="Henkilökunta: asiakasorganisaatio, jonka ketjuun kommentti kirjoitetaan "
                          "(oletus: projektin ainoa jako; usea jako → pakollinen)")


@router.get("/api/projects/{project_id}/comments")
def list_comments(project_id: str, response: Response, customer_org_id: Optional[uuid.UUID] = Query(None),
                  limit: int = Limit, offset: int = Offset, ctx: Ctx = Depends(get_ctx), db: Session = Depends(get_db)):
    """Projektin kommentit. Ketju = projekti + asiakasorganisaatio (asiakas näkee vain oman ketjunsa); henkilökunta
    näkee kaikki ketjut tai suodattaa `customer_org_id`:llä."""
    p = svc.get_project(db, ctx, project_id)
    rows, total = ps.list_comments(db, p, limit, offset, customer_org_id=customer_org_id)
    _total(response, total)
    return rows


@router.post("/api/projects/{project_id}/comments", status_code=201)
def add_comment(project_id: str, body: CommentIn, ctx: Ctx = Depends(require_editor), db: Session = Depends(get_db)):
    p = svc.get_project(db, ctx, project_id)
    thread = ps.resolve_customer_org(db, p, body.customer_org_id, required=True, what="keskusteluketju")
    c = ps.add_comment(db, p, ctx, "staff", body.body, thread)
    db.commit()
    return ps.comment_json(c, ctx.user.display_name, ctx.org.name)


# ------------------------------------------------------------------ organisaatio ja valmistajalista

@router.get("/api/org")
def get_org(ctx: Ctx = Depends(get_ctx)):
    return {"id": str(ctx.org_id), "name": ctx.org.name, "kind": ctx.org_kind,
            "accepts_quote_requests": bool(getattr(ctx.org, "accepts_quote_requests", False)), "role": ctx.role,
            "language": ctx.org.language, "country": ctx.org.country, "display_currency": ctx.org.display_currency,
            "slug": ctx.org.slug}


class OrgSettingsIn(In):
    accepts_quote_requests: bool


@router.patch("/api/org/settings")
def patch_org_settings(body: OrgSettingsIn, ctx: Ctx = Depends(require_manufacturer_owner), db: Session = Depends(get_db)):
    org = db.get(Organization, ctx.org_id)
    before = org.accepts_quote_requests
    org.accepts_quote_requests = body.accepts_quote_requests
    audit(db, ctx, "org.settings", "organization", str(org.id), {"accepts_quote_requests": [before, body.accepts_quote_requests]})
    db.commit()
    return {"id": str(org.id), "name": org.name, "kind": org.kind, "accepts_quote_requests": org.accepts_quote_requests}


@router.get("/api/manufacturers")
def list_manufacturers(response: Response, limit: int = Limit, offset: int = Offset,
                       country: Optional[str] = Query(None, min_length=2, max_length=2, pattern="^[A-Za-z]{2}$",
                                                      description="Vaihe 5: vain valmistajat, jotka toimittavat tähän maahan"),
                       ctx: Ctx = Depends(get_ctx), db: Session = Depends(get_db)):
    """Valmistajat, joille voi lähettää tarjouspyynnön (avoimesti vastaanottavat; jälleenmyyjälle myös sopimusvalmistajat).
    `country` (vaihe 5) suodattaa toimitusmaan mukaan."""
    if ctx.is_manufacturer:
        raise forbidden("Toiminto on tarkoitettu asiakas- ja jälleenmyyjäorganisaatioille.")
    rows, total = ss.list_manufacturers(db, ctx, limit, offset, country)
    _total(response, total)
    return rows


# ------------------------------------------------------------------ tarjouspyynnöt

class QuoteRequestIn(In):
    project_id: uuid.UUID
    manufacturer_org_id: Optional[uuid.UUID] = None
    message: Optional[Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]] = None
    customer_id: Optional[uuid.UUID] = Field(None, description="Jälleenmyyjän asiakas (vain jälleenmyyjälle)")


@router.post("/api/quote-requests", status_code=201)
def create_quote_request(body: QuoteRequestIn, ctx: Ctx = Depends(get_ctx), db: Session = Depends(get_db)):
    """Tarjouspyyntö valmistajalle. (A) oma projekti (kuluttaja/jälleenmyyjä): projekti kopioidaan valmistajalle ja kopio
    jaetaan pyytäjälle; (B) valmistajan sinulle jakama projekti: pyyntö samalle projektille."""
    from sqlalchemy.exc import IntegrityError
    try:
        qr = ss.create_quote_request(db, ctx, body.project_id, body.manufacturer_org_id, body.message, body.customer_id)
        db.commit()
    except IntegrityError:          # BUG-025: uq_quote_requests_open (rinnakkainen kaksoispyyntö)
        db.rollback()
        raise ApiError(409, "ALREADY_REQUESTED", "Tästä projektista on jo avoin tarjouspyyntö tälle valmistajalle.") from None
    return ss.quote_request_detail(db, ctx, qr)


@router.get("/api/quote-requests")
def list_quote_requests(response: Response, status: Optional[Literal["new", "in_progress", "quoted", "closed"]] = None,
                        limit: int = Limit, offset: int = Offset, ctx: Ctx = Depends(get_ctx),
                        db: Session = Depends(get_db)):
    """Valmistajalle: tarjouspyyntöjono (variant internal). Muille: omat pyynnöt (variant requester)."""
    rows, total = ss.list_quote_requests(db, ctx, status, limit, offset)
    _total(response, total)
    return rows


@router.get("/api/quote-requests/{qr_id}")
def get_quote_request(qr_id: str, ctx: Ctx = Depends(get_ctx), db: Session = Depends(get_db)):
    qr = ss.load_quote_request(db, ctx, qr_id, side="manufacturer" if ctx.is_manufacturer else "requester")
    return ss.quote_request_detail(db, ctx, qr)


@router.post("/api/quote-requests/{qr_id}/start")
def start_quote_request(qr_id: str, ctx: Ctx = Depends(require_manufacturer_editor), db: Session = Depends(get_db)):
    qr = ss.load_quote_request(db, ctx, qr_id, side="manufacturer", lock=True)
    ss.start_quote_request(db, ctx, qr)
    db.commit()
    return ss.quote_request_detail(db, ctx, qr)


class CloseIn(In):
    reason: Literal["declined", "other"] = "other"
    note: Optional[Note] = None


@router.post("/api/quote-requests/{qr_id}/close")
def close_quote_request(qr_id: str, body: CloseIn = Body(default_factory=CloseIn),
                        ctx: Ctx = Depends(require_manufacturer_editor), db: Session = Depends(get_db)):
    qr = ss.load_quote_request(db, ctx, qr_id, side="manufacturer", lock=True)
    ss.close_quote_request(db, ctx, qr, body.reason, body.note)
    db.commit()
    return ss.quote_request_detail(db, ctx, qr)


@router.post("/api/quote-requests/{qr_id}/withdraw")
def withdraw_quote_request(qr_id: str, body: CloseIn = Body(default_factory=CloseIn), ctx: Ctx = Depends(get_ctx),
                           db: Session = Depends(get_db)):
    """Pyytäjä perumaan oman pyyntönsä (→ closed, syy withdrawn)."""
    from ..services.portal import WRITE_ROLES
    if ctx.is_manufacturer:
        raise forbidden("Toiminto on tarkoitettu pyytäjälle.")
    if ctx.role not in WRITE_ROLES:
        raise forbidden("Katselijan rooli ei voi perua tarjouspyyntöä.")
    qr = ss.load_quote_request(db, ctx, qr_id, side="requester", lock=True)
    mctx = ss.manager_ctx(ctx, db.get(Organization, qr.organization_id))
    ss.close_quote_request(db, mctx, qr, "withdrawn", body.note, by_requester=True)
    db.commit()
    return ss.quote_request_detail(db, ctx, qr)


# ------------------------------------------------------------------ tilaukset

Text2000 = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]


class OrderIn(In):
    delivery_address: Optional[dict] = None
    customer_name: Optional[Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]] = None
    customer_notes: Optional[Text2000] = Field(None, description="NÄKYY asiakkaalle (tilausnäkymässä)")
    internal_notes: Optional[Text2000] = Field(None, description="Vain valmistajan sisäinen näkymä (owner/designer)")
    notes: Optional[Text2000] = Field(None, description="Vanhentunut alias: tallentuu kenttään customer_notes (näkyy asiakkaalle)")

    @field_validator("delivery_address")
    @classmethod
    def _addr(cls, v):
        return check_address(v)


@router.post("/api/projects/{project_id}/quotations/{quotation_id}/order", status_code=201)
def create_order(project_id: str, quotation_id: str, body: OrderIn = Body(default_factory=OrderIn),
                 ctx: Ctx = Depends(require_manufacturer_editor), db: Session = Depends(get_db)):
    """Luo tilausluonnoksen hyväksytystä tarjouksesta (tilaus: draft)."""
    p = svc.get_project(db, ctx, project_id, for_update=True)
    q = qs.load(db, ctx, p, quotation_id, for_update=True)
    if body.notes is not None and body.customer_notes is not None:
        raise ApiError(422, "VALIDATION_ERROR", "Anna vain customer_notes (notes on vanhentunut alias).")
    o = ss.create_order(db, ctx, p, q, delivery_address=body.delivery_address, customer_name=body.customer_name,
                        customer_notes=body.customer_notes if body.customer_notes is not None else body.notes,
                        internal_notes=body.internal_notes)
    db.commit()
    return ss.order_detail(db, o, "internal", with_blockers=True)


@router.get("/api/orders")
def list_orders(response: Response, status: Optional[Literal["draft", "confirmed", "in_production", "delivered",
                                                             "completed", "cancelled"]] = None,
                limit: int = Limit, offset: int = Offset, ctx: Ctx = Depends(get_ctx), db: Session = Depends(get_db)):
    """Tilaukset kutsujan näkökulmasta: valmistaja (internal), jälleenmyyjä (oma myynti + provisio, ei luonnoksia),
    asiakas (jaettujen projektien tilaukset, ei luonnoksia)."""
    rows, total = ss.list_orders(db, ctx, status, limit, offset)
    _total(response, total)
    return rows


@router.get("/api/orders/{order_id}")
def get_order(order_id: str, ctx: Ctx = Depends(get_ctx), db: Session = Depends(get_db)):
    o = ss.load_order_for_viewer(db, ctx, order_id)
    v = ss.order_variant(ctx)
    return ss.order_detail(db, o, v, with_blockers=(v == "internal"))


class OrderActionIn(In):
    note: Optional[Note] = Field(None, description="NÄKYY asiakkaalle tilaustapahtuman historiassa (cancel: myös cancel_reason)")
    acknowledge_example_prices: bool = False


def _order_act(action: str, order_id: str, body: OrderActionIn, ctx: Ctx, db: Session):
    o0 = ss.load_order(db, ctx, order_id)
    project = svc.get_project(db, ctx, str(o0.project_id), for_update=True)     # sama lukitusjärjestys kuin tarjouksilla
    o = ss.load_order(db, ctx, order_id, lock=True)
    ss.order_transition(db, ctx, o, project, action, body.note, body.acknowledge_example_prices)
    db.commit()
    return ss.order_detail(db, o, "internal", with_blockers=True)


@router.post("/api/orders/{order_id}/confirm")
def confirm_order(order_id: str, body: OrderActionIn = Body(default_factory=OrderActionIn),
                  ctx: Ctx = Depends(require_manufacturer_owner), db: Session = Depends(get_db)):
    """draft → confirmed (vain owner). Estetty (409 PRODUCTION_BLOCKED + details.reasons), jos suunnitelma on
    production_blocked (CLAUDE.md §14); vanhentunut malli → 409 STALE; esimerkkihinnat → acknowledge_example_prices."""
    return _order_act("confirm", order_id, body, ctx, db)


@router.post("/api/orders/{order_id}/start-work")
def start_work(order_id: str, body: OrderActionIn = Body(default_factory=OrderActionIn),
                     ctx: Ctx = Depends(require_manufacturer_owner), db: Session = Depends(get_db)):
    return _order_act("start_production", order_id, body, ctx, db)


@router.post("/api/orders/{order_id}/mark-delivered")
def mark_delivered(order_id: str, body: OrderActionIn = Body(default_factory=OrderActionIn),
                   ctx: Ctx = Depends(require_manufacturer_owner), db: Session = Depends(get_db)):
    return _order_act("mark_delivered", order_id, body, ctx, db)


@router.post("/api/orders/{order_id}/complete")
def complete_order(order_id: str, body: OrderActionIn = Body(default_factory=OrderActionIn),
                   ctx: Ctx = Depends(require_manufacturer_owner), db: Session = Depends(get_db)):
    return _order_act("complete", order_id, body, ctx, db)


@router.post("/api/orders/{order_id}/cancel")
def cancel_order(order_id: str, body: OrderActionIn, ctx: Ctx = Depends(require_manufacturer_owner),
                 db: Session = Depends(get_db)):
    """Peruutus (syy `note` pakollinen): draft/confirmed/in_production → cancelled; avoimet toimitukset perutaan."""
    return _order_act("cancel", order_id, body, ctx, db)


class PurchaseDraftIn(In):
    delivery_address: Optional[Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]] = None
    requested_delivery_date: Optional[date] = None
    notes: Optional[Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]] = None


@router.post("/api/orders/{order_id}/purchase-order-draft", status_code=201)
def order_purchase_order_draft(order_id: str, body: PurchaseDraftIn = Body(default_factory=PurchaseDraftIn),
                               ctx: Ctx = Depends(require_manufacturer_editor), db: Session = Depends(get_db)):
    """Hankintaluonnos Vaaralle (työkalu create_purchase_order_draft). EI lähetystä: lähetetyksi merkitseminen on
    erillinen owner-toiminto (`POST /api/purchase-orders/{id}/mark-sent`) eikä sekään lähetä mitään."""
    o0 = ss.load_order(db, ctx, order_id)
    svc.get_project(db, ctx, str(o0.project_id), for_update=True)
    o = ss.load_order(db, ctx, order_id, lock=True)
    args: dict[str, Any] = {"delivery_address": body.delivery_address, "notes": body.notes,
                            "requested_delivery_date": body.requested_delivery_date.isoformat()
                            if body.requested_delivery_date else None}
    res = ss.create_order_purchase_draft(db, ctx, o, args)
    db.commit()
    return {"order_id": str(o.id), "purchase_order_id": res["purchase_order_id"], "number": res["number"],
            "status": res["status"], "sent": False}


@router.post("/api/purchase-orders/{po_id}/mark-sent")
def mark_po_sent(po_id: str, ctx: Ctx = Depends(require_manufacturer_owner), db: Session = Depends(get_db)):
    """Merkitsee hyväksytyn tilausluonnoksen lähetetyksi (vain owner). Pelkkä tilamerkintä: mitään ei lähetetä."""
    from .projects import _po_json
    try:
        pid = uuid.UUID(po_id)
    except ValueError:
        raise not_found("Tilausluonnosta") from None
    po = db.scalar(select(PurchaseOrder).where(PurchaseOrder.id == pid, PurchaseOrder.organization_id == ctx.org_id)
                   .with_for_update().execution_options(populate_existing=True))
    if po is None:
        raise not_found("Tilausluonnosta")
    ss.mark_purchase_order_sent(db, ctx, po)
    db.commit()
    return _po_json(po)


# ------------------------------------------------------------------ toimitukset

class ShipmentIn(In):
    planned_date: Optional[date] = None
    delivery_address: Optional[dict] = None
    tracking_note: Optional[Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]] = Field(
        None, description="NÄKYY asiakkaalle toimituksen tiedoissa")

    @field_validator("delivery_address")
    @classmethod
    def _addr(cls, v):
        return check_address(v)

    @field_validator("planned_date")
    @classmethod
    def _date(cls, v):
        if v is not None and not (date(2020, 1, 1) <= v <= date.today() + timedelta(days=365 * 3)):
            raise ValueError("planned_date on 2020-01-01 … tänään + 3 vuotta")
        return v


class ShipmentNoteIn(In):
    note: Optional[Note] = Field(None, description="NÄKYY asiakkaalle toimitustapahtuman historiassa")


@router.get("/api/orders/{order_id}/shipments")
def list_shipments(order_id: str, ctx: Ctx = Depends(get_ctx), db: Session = Depends(get_db)):
    o = ss.load_order_for_viewer(db, ctx, order_id)
    return ss.order_detail(db, o, "customer")["shipments"]


def _locked(order_id: str, ctx: Ctx, db: Session):
    o = ss.load_order(db, ctx, order_id, lock=True)
    return o


@router.post("/api/orders/{order_id}/shipments", status_code=201)
def create_shipment(order_id: str, body: ShipmentIn = Body(default_factory=ShipmentIn),
                    ctx: Ctx = Depends(require_manufacturer_editor), db: Session = Depends(get_db)):
    o = _locked(order_id, ctx, db)
    sh = ss.create_shipment(db, ctx, o, body.planned_date, body.delivery_address, body.tracking_note)
    db.commit()
    return ss.shipment_json(sh, [])


@router.patch("/api/orders/{order_id}/shipments/{shipment_id}")
def update_shipment(order_id: str, shipment_id: str, body: ShipmentIn,
                    ctx: Ctx = Depends(require_manufacturer_editor), db: Session = Depends(get_db)):
    o = _locked(order_id, ctx, db)
    sh = ss.load_shipment(db, o, shipment_id, lock=True)
    ss.update_shipment(db, ctx, o, sh, {k: getattr(body, k) for k in body.model_fields_set})
    db.commit()
    return ss.shipment_json(sh, [])


def _ship_act(action: str, order_id: str, shipment_id: str, body: ShipmentNoteIn, ctx: Ctx, db: Session):
    o = _locked(order_id, ctx, db)
    sh = ss.load_shipment(db, o, shipment_id, lock=True)
    ss.shipment_transition(db, ctx, o, sh, action, body.note)
    db.commit()
    return ss.shipment_json(sh, [])


@router.post("/api/orders/{order_id}/shipments/{shipment_id}/dispatch")
def dispatch_shipment(order_id: str, shipment_id: str, body: ShipmentNoteIn = Body(default_factory=ShipmentNoteIn),
                      ctx: Ctx = Depends(require_manufacturer_editor), db: Session = Depends(get_db)):
    return _ship_act("dispatch", order_id, shipment_id, body, ctx, db)


@router.post("/api/orders/{order_id}/shipments/{shipment_id}/deliver")
def deliver_shipment(order_id: str, shipment_id: str, body: ShipmentNoteIn = Body(default_factory=ShipmentNoteIn),
                     ctx: Ctx = Depends(require_manufacturer_editor), db: Session = Depends(get_db)):
    return _ship_act("deliver", order_id, shipment_id, body, ctx, db)


@router.post("/api/orders/{order_id}/shipments/{shipment_id}/cancel")
def cancel_shipment(order_id: str, shipment_id: str, body: ShipmentNoteIn = Body(default_factory=ShipmentNoteIn),
                    ctx: Ctx = Depends(require_manufacturer_editor), db: Session = Depends(get_db)):
    return _ship_act("cancel", order_id, shipment_id, body, ctx, db)


# ------------------------------------------------------------------ jälleenmyyjät

class AgreementPatch(In):
    commission_pct: Optional[Pct] = None
    active: Optional[bool] = None


@router.get("/api/resellers")
def list_resellers(response: Response, limit: int = Limit, offset: int = Offset, ctx: Ctx = Depends(require_editor),
                   db: Session = Depends(get_db)):
    """Valmistajalle: jälleenmyyjäsopimukset. Jälleenmyyjälle: omat sopimukset (provisio-%, aktiivisuus)."""
    if not (ctx.is_manufacturer or ctx.is_reseller):
        raise forbidden("Toiminto on tarkoitettu valmistaja- ja jälleenmyyjäorganisaatiolle.")
    rows, total = ss.list_agreements(db, ctx, limit, offset)
    _total(response, total)
    return rows


@router.patch("/api/resellers/{agreement_id}")
def patch_reseller(agreement_id: str, body: AgreementPatch, ctx: Ctx = Depends(require_manufacturer_owner),
                   db: Session = Depends(get_db)):
    if body.commission_pct is None and body.active is None:
        raise ApiError(422, "VALIDATION_ERROR", "Anna commission_pct ja/tai active.")
    a = ss.update_agreement(db, ctx, agreement_id, body.commission_pct, body.active)
    db.commit()
    return ss.agreement_json(a, ps.org_names(db, {a.manufacturer_org_id, a.reseller_org_id}))


@router.get("/api/resellers/summary")
def reseller_summary(frm: Optional[date] = Query(None, alias="from"), to: Optional[date] = None,
                     ctx: Ctx = Depends(require_editor), db: Session = Depends(get_db)):
    """Jälleenmyyjän oma myynti ja provisio (vain omat tilaukset)."""
    if not ctx.is_reseller:
        raise forbidden("Toiminto on tarkoitettu jälleenmyyjäorganisaatiolle.")
    return ss.reseller_summary(db, ctx, frm, to)


@router.get("/api/reports/reseller-sales")
def reseller_sales(response: Response, frm: Optional[date] = Query(None, alias="from"), to: Optional[date] = None,
                   limit: int = Limit, offset: int = Offset, ctx: Ctx = Depends(require_manufacturer_editor),
                   db: Session = Depends(get_db)):
    """Myynti per jälleenmyyjä (valmistajalle): vahvistetut tilaukset, veroton hinta ja provisio senteissä."""
    rep, total = ss.reseller_sales_report(db, ctx, frm, to, limit, offset)
    _total(response, total)
    return rep
