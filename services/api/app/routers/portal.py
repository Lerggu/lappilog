"""Asiakasportaali (vaihe 3): kutsun hyväksyntä (julkinen) sekä jaettujen projektien, tarjousten ja kommenttien reitit.

Kaikki portaalireitit rajataan `project_shares`-jaolla (ei jakoa → 404) ja palauttavat vain asiakasversiot
(luottamusraja D-011): ei kustannuksia, katteita, sisäisiä huomautuksia eikä käyttäjätunnisteita.
"""
from __future__ import annotations

import hashlib
import re
from typing import Annotated, Literal, Optional

from fastapi import APIRouter, Body, Depends, Query, Request, Response
from fastapi.responses import Response as RawResponse
from pydantic import Field, StringConstraints
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..auth import Ctx, create_token, get_ctx
from ..db import get_db
from ..db.models import Customer, Quotation
from ..errors import ApiError, not_found
from ..exports.quotation_pdf import quotation_pdf
from ..quotation_schemas import DecisionIn
from ..ratelimit import check_invite_accept, heavy_compute, invite_accept_failed
from ..services import engine as eng
from ..services import portal as ps
from ..services import projects as svc
from ..services import quotations as qs
from ..services import sales as sales_svc
from ..services.audit import audit
from ..validation import In
from .auth import _client_ip, _me

router = APIRouter(tags=["portal"])

Limit = Query(50, ge=1, le=200)
Offset = Query(0, ge=0, le=100_000)


# ------------------------------------------------------------------ julkinen: kutsun hyväksyntä

class AcceptIn(In):
    password: str = Field(min_length=1, max_length=200)
    display_name: Optional[str] = Field(None, min_length=1, max_length=200)


def _token_ok(token: str) -> str:
    if not re.fullmatch(r"[A-Za-z0-9_-]{20,100}", token):
        raise ApiError(404, "INVITATION_NOT_FOUND", "Kutsu ei kelpaa.")
    return token


@router.get("/api/invite/{token}")
def preview_invite(token: str, request: Request, db: Session = Depends(get_db)):
    """Kutsun esikatselu (julkinen, ei kirjautumista). Virheelliset yritykset rajoitetaan per IP."""
    ip = _client_ip(request)
    check_invite_accept(ip)
    try:
        return ps.preview_invitation(db, _token_ok(token))
    except ApiError as e:
        if e.status_code in (404, 410):
            invite_accept_failed(ip)
        raise


@router.post("/api/invite/{token}/accept", status_code=201)
def accept_invite(token: str, body: AcceptIn, request: Request, db: Session = Depends(get_db)):
    """Hyväksyy kertakäyttöisen kutsun: luo käyttäjän ja jäsenyyden (+ asiakas-/jälleenmyyjäorganisaation ja jaon).
    Vastaus kuten kirjautuminen (token = JWT). Uusi tili: email_verified=false (SEC-035). Jos sähköpostilla on jo tili,
    `password` on tilin oma salasana (väärä → 401 INVITATION_CANNOT_ACCEPT; tili jo organisaatiossa → 409
    ACCOUNT_IN_ORGANIZATION)."""
    ip = _client_ip(request)
    check_invite_accept(ip)
    try:
        user, org, role = ps.accept_invitation(db, _token_ok(token), body.password, body.display_name, ip)
    except ApiError as e:
        db.rollback()
        if e.status_code in (404, 410):
            invite_accept_failed(ip)
        raise
    db.commit()
    return {"token": create_token(user.id, org.id), "token_type": "bearer", **_me(user, org, role)}


# ------------------------------------------------------------------ portaali: projektit

def _total(response: Response, n: int) -> None:
    response.headers["X-Total-Count"] = str(n)


@router.get("/api/portal/projects")
def portal_projects(response: Response, limit: int = Limit, offset: int = Offset, ctx: Ctx = Depends(get_ctx),
                    db: Session = Depends(get_db)):
    """Minulle (organisaatiolleni) jaetut projektit, sivutettu."""
    rows, total = ps.list_portal_projects(db, ctx, limit, offset)
    _total(response, total)
    return rows


@router.get("/api/portal/projects/{project_id}")
def portal_project(project_id: str, ctx: Ctx = Depends(get_ctx), db: Session = Depends(get_db)):
    a = ps.portal_access(db, ctx, project_id)
    pv = svc.version_row(db, a.project)
    return {"project": {"id": str(a.project.id), "name": a.project.name, "status": pv.status,
                        "current_version": a.project.current_version, "owner_organization": a.owner_org.name,
                        "updated_at": ps._iso(a.project.updated_at)},
            "spec": pv.spec, "version": pv.version, "role": ctx.role, "access": a.share.role}


@router.get("/api/portal/projects/{project_id}/model")
def portal_model(project_id: str, ctx: Ctx = Depends(get_ctx), db: Session = Depends(get_db)):
    a = ps.portal_access(db, ctx, project_id)
    spec = svc.spec_of(svc.version_row(db, a.project))
    m = eng.model_for(spec)
    return m.model_dump(mode="json")


# ------------------------------------------------------------------ portaali: tarjoukset

def _load_visible(db: Session, a: ps.PortalAccess, quotation_id: str, *, lock: bool = False) -> Quotation:
    import uuid as _uuid
    try:
        qid = _uuid.UUID(str(quotation_id))
    except ValueError:
        raise not_found("Tarjousta") from None
    stmt = select(Quotation).where(Quotation.id == qid, Quotation.project_id == a.project.id,
                                   Quotation.organization_id == a.project.organization_id,
                                   Quotation.customer_org_id == a.share.customer_org_id,
                                   ps.visible_quotation_filter())
    if lock:
        stmt = stmt.with_for_update().execution_options(populate_existing=True)
    q = db.scalar(stmt)
    if q is None:
        raise not_found("Tarjousta")
    return q


@router.get("/api/portal/projects/{project_id}/quotations")
def portal_quotations(project_id: str, response: Response, limit: int = Limit, offset: int = Offset,
                      ctx: Ctx = Depends(get_ctx), db: Session = Depends(get_db)):
    a = ps.portal_access(db, ctx, project_id)
    cond = (Quotation.project_id == a.project.id, Quotation.organization_id == a.project.organization_id,
            Quotation.customer_org_id == a.share.customer_org_id, ps.visible_quotation_filter())
    _total(response, db.scalar(select(func.count()).select_from(Quotation).where(*cond)) or 0)
    rows = db.scalars(select(Quotation).where(*cond).order_by(Quotation.created_at.desc(), Quotation.number.desc())
                      .limit(limit).offset(offset)).all()
    ch = qs.current_hash(db, a.project)
    return [qs.view_json(q, "customer", ch) for q in rows]


@router.get("/api/portal/projects/{project_id}/quotations/{quotation_id}")
def portal_quotation(project_id: str, quotation_id: str, ctx: Ctx = Depends(get_ctx), db: Session = Depends(get_db)):
    a = ps.portal_access(db, ctx, project_id)
    q = _load_visible(db, a, quotation_id)
    return qs.view_json(q, "customer", qs.current_hash(db, a.project))


@router.get("/api/portal/projects/{project_id}/quotations/{quotation_id}/pdf")
def portal_quotation_pdf(project_id: str, quotation_id: str,
                         lang: Optional[Literal["fi", "sv", "en", "de"]] = Query(None, description="Dokumentin kieli (oletus: käyttäjän kieli, vaihe 5)"),
                         ctx: Ctx = Depends(get_ctx), db: Session = Depends(get_db)):
    a = ps.portal_access(db, ctx, project_id)
    q = _load_visible(db, a, quotation_id)
    customer = db.scalar(select(Customer.name).where(Customer.id == a.project.customer_id,
                                                     Customer.organization_id == a.project.organization_id)) \
        if a.project.customer_id else None
    with heavy_compute():
        body = quotation_pdf(view=qs.view_json(q, "customer", qs.current_hash(db, a.project)),
                             project_name=a.project.name, customer_label=customer, lang=ctx.lang)
    audit(db, a.owner_ctx, "quotation.pdf", "quotation", str(q.id),
          {"variant": "customer", "number": q.number, "bytes": len(body), "actor_org_id": str(ctx.org_id)})
    db.commit()
    fn = re.sub(r"[^A-Za-z0-9_-]+", "_", f"{a.project.name}_{q.number}_customer").strip("_")[:90] + ".pdf"
    return RawResponse(content=body, media_type="application/pdf",
                       headers={"Content-Disposition": f'attachment; filename="{fn}"', "Cache-Control": "no-store",
                                "X-Project-Version": str(q.version),
                                "X-Content-SHA256": hashlib.sha256(body).hexdigest()})


def _decide(action: str, project_id: str, quotation_id: str, ctx: Ctx, db: Session, note: Optional[str],
            ack: bool):
    a = ps.portal_access(db, ctx, project_id, "decide", lock=True)
    q = _load_visible(db, a, quotation_id, lock=True)
    via = "reseller" if ctx.is_reseller else "customer"
    q = qs.transition(db, a.owner_ctx, a.project, q, action, note, ack, via=via)
    audit(db, a.owner_ctx, "quotation.portal_decision", "quotation", str(q.id),
          {"action": action, "number": q.number, "actor_org_id": str(ctx.org_id), "via": via})
    sales_svc.on_quotation_event(db, a.owner_ctx, a.project, q, action)
    db.commit()
    db.refresh(q)
    return qs.view_json(q, "customer", qs.current_hash(db, a.project))


@router.post("/api/portal/projects/{project_id}/quotations/{quotation_id}/accept")
def portal_accept(project_id: str, quotation_id: str, body: DecisionIn = Body(default_factory=DecisionIn),
                  ctx: Ctx = Depends(get_ctx), db: Session = Depends(get_db)):
    """Asiakkaan oma hyväksyntä: vain lähetetystä tarjouksesta; esimerkkihinnat vaativat acknowledge_example_prices."""
    return _decide("accept", project_id, quotation_id, ctx, db, body.note, body.acknowledge_example_prices)


@router.post("/api/portal/projects/{project_id}/quotations/{quotation_id}/reject")
def portal_reject(project_id: str, quotation_id: str, body: DecisionIn = Body(default_factory=DecisionIn),
                  ctx: Ctx = Depends(get_ctx), db: Session = Depends(get_db)):
    return _decide("reject", project_id, quotation_id, ctx, db, body.note, False)


# ------------------------------------------------------------------ portaali: kommentit

class CommentIn(In):
    body: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]


@router.get("/api/portal/projects/{project_id}/comments")
def portal_comments(project_id: str, response: Response, limit: int = Limit, offset: int = Offset,
                    ctx: Ctx = Depends(get_ctx), db: Session = Depends(get_db)):
    a = ps.portal_access(db, ctx, project_id)
    rows, total = ps.list_comments(db, a.project, limit, offset, customer_org_id=a.share.customer_org_id)
    _total(response, total)
    return rows


@router.post("/api/portal/projects/{project_id}/comments", status_code=201)
def portal_add_comment(project_id: str, body: CommentIn, ctx: Ctx = Depends(get_ctx), db: Session = Depends(get_db)):
    a = ps.portal_access(db, ctx, project_id, "write")
    c = ps.add_comment(db, a.project, ctx, "customer", body.body.strip(), a.share.customer_org_id)
    db.commit()
    return ps.comment_json(c, ctx.user.display_name, ctx.org.name)
