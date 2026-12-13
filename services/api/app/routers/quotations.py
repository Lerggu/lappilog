"""Tarjoukset (vaihe 2): luonti, muokkaus, tilakone, PDF. Ks. docs/API.md "Tarjoukset"."""
from __future__ import annotations

import hashlib
import re
import uuid
from typing import Any, Literal, Optional

from fastapi import APIRouter, Body, Depends, Query
from fastapi.responses import Response
from pydantic import Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..auth import Ctx, get_ctx, require_editor, require_owner
from ..db import get_db
from ..errors import forbidden, not_found
from ..db.models import Customer, Document, Quotation
from ..exports.quotation_pdf import quotation_pdf
from ..quotation_schemas import DecisionIn, QuotationCreate, QuotationPatch
from ..ratelimit import heavy_compute
from ..services import engine as eng
from ..services import projects as svc
from ..services import quotations as qs
from ..services import sales as sales_svc
from ..services.audit import audit
from ..validation import In

router = APIRouter(prefix="/api/projects/{project_id}/quotations", tags=["quotations"])


def _guard_internal_fields(ctx: Ctx, fields: dict) -> None:
    """P1: kate, sisäiset huomautukset ja käsinrivit vain valmistajaorganisaation owner/designer-roolille."""
    if ctx.can_see_internal:
        return
    bad = sorted(k for k, val in fields.items() if val not in (None, [], {}))
    if bad:
        raise forbidden(f"Kenttiä {', '.join(bad)} voi asettaa vain valmistajaorganisaation omistaja tai suunnittelija.")


def _lock_project(db: Session, ctx: Ctx, project_id: str):
    return svc.get_project(db, ctx, project_id, for_update=True)


@router.get("")
def list_quotations(project_id: str, response: Response, variant: Optional[str] = Query(None),
                    limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0, le=100_000),
                    ctx: Ctx = Depends(get_ctx), db: Session = Depends(get_db)):
    """Tarjoukset (uusin ensin), sivutettu (limit oletus 50, max 200). Oletus: sisäinen valmistajaorganisaation
    omistajalle/suunnittelijalle, muille asiakasversio; katselija näkee vain tarkastetut tilat. GET ei kirjoita:
    päättynyt voimassaolo lasketaan vastaukseen lennossa. Kokonaismäärä otsikossa X-Total-Count."""
    v = qs.resolve_variant(ctx, variant)
    p = svc.get_project(db, ctx, project_id)
    cond = [Quotation.project_id == p.id, Quotation.organization_id == ctx.org_id]
    if qs.is_viewer(ctx):
        cond.append(Quotation.status.in_(qs.VIEWER_STATUSES))
    total = db.scalar(select(func.count()).select_from(Quotation).where(*cond)) or 0
    rows = db.scalars(select(Quotation).where(*cond).order_by(Quotation.created_at.desc(), Quotation.number.desc())
                      .limit(limit).offset(offset)).all()
    if response is not None:
        response.headers["X-Total-Count"] = str(total)
    ch = qs.current_hash(db, p)
    return [qs.view_json(q, v, ch) for q in rows]


@router.post("", status_code=201)
def create_quotation(project_id: str, body: QuotationCreate = Body(default_factory=QuotationCreate),
                     ctx: Ctx = Depends(require_editor), db: Session = Depends(get_db)):
    _guard_internal_fields(ctx, {"margin_pct": body.margin_pct, "internal_notes": body.internal_notes,
                                 "manual_lines": body.manual_lines})
    p = svc.get_project(db, ctx, project_id, for_update=True)
    pv = svc.version_row(db, p)
    spec = svc.spec_of(pv)
    model = eng.model_for(spec)
    q = qs.create_quotation(db, ctx, p, pv, spec, model, customer_name=body.customer_name, notes=body.notes,
                            internal_notes=body.internal_notes, valid_days=body.valid_days, terms=body.terms,
                            delivery_scope=body.delivery_scope, vat_pct=body.vat_pct, margin_pct=body.margin_pct,
                            extras=body.extras, manual_lines=body.manual_lines, supersedes_id=body.supersedes_id,
                            customer_org_id=body.customer_org_id, display_currency=body.display_currency,
                            fx_rate=body.fx_rate, fx_source=body.fx_source)
    db.commit()
    db.refresh(q)
    return qs.view_json(q, qs.resolve_variant(ctx, None), qs.current_hash(db, p))


@router.get("/{quotation_id}")
def get_quotation(project_id: str, quotation_id: str, variant: Optional[str] = Query(None),
                  ctx: Ctx = Depends(get_ctx), db: Session = Depends(get_db)):
    v = qs.resolve_variant(ctx, variant)
    p = svc.get_project(db, ctx, project_id)
    q = qs.load(db, ctx, p, quotation_id)
    if not qs.visible_to(ctx, q):
        raise not_found("Tarjousta")
    return qs.view_json(q, v, qs.current_hash(db, p))


@router.patch("/{quotation_id}")
def patch_quotation(project_id: str, quotation_id: str, body: QuotationPatch, ctx: Ctx = Depends(require_editor),
                    db: Session = Depends(get_db)):
    upd = {k: getattr(body, k) for k in body.model_fields_set}
    _guard_internal_fields(ctx, {k: upd.get(k) for k in ("margin_pct", "internal_notes", "manual_lines",
                                                         "line_margins")})
    p = _lock_project(db, ctx, project_id)
    q = qs.load(db, ctx, p, quotation_id, for_update=True)
    q = qs.update_quotation(db, ctx, p, q, upd)
    db.commit()
    db.refresh(q)
    return qs.view_json(q, qs.resolve_variant(ctx, None), qs.current_hash(db, p))


def _act(action: str, project_id: str, quotation_id: str, ctx: Ctx, db: Session, note: Optional[str] = None,
         acknowledge_example_prices: bool = False, customer_org_id: Optional[uuid.UUID] = None):
    """Tilasiirto projektirivin lukolla (SELECT … FOR UPDATE): estää kilpailun projektimuutoksen kanssa (SEC-028)."""
    p = _lock_project(db, ctx, project_id)
    q = qs.load(db, ctx, p, quotation_id, for_update=True)
    if action == "send" and customer_org_id is not None and q.status in ("draft", "reviewed"):
        from ..services.portal import resolve_customer_org
        q.customer_org_id = resolve_customer_org(db, p, customer_org_id)
    q = qs.transition(db, ctx, p, q, action, note, acknowledge_example_prices, via="staff")
    sales_svc.on_quotation_event(db, ctx, p, q, action)       # vaihe 3: tarjouspyynnön tila seuraa tarjousta
    db.commit()
    db.refresh(q)
    return qs.view_json(q, qs.resolve_variant(ctx, None), qs.current_hash(db, p))


@router.post("/{quotation_id}/review")
def review(project_id: str, quotation_id: str, ctx: Ctx = Depends(require_owner), db: Session = Depends(get_db)):
    """Sisäinen tarkastus (vain omistaja): draft → reviewed."""
    return _act("review", project_id, quotation_id, ctx, db)


class SendIn(In):
    customer_org_id: Optional[uuid.UUID] = Field(None, description="Vastaanottaja, jos tarjousta ei ole vielä osoitettu")


@router.post("/{quotation_id}/send")
def send(project_id: str, quotation_id: str, body: SendIn = Body(default_factory=SendIn),
         ctx: Ctx = Depends(require_owner), db: Session = Depends(get_db)):
    """reviewed → sent. Vain tilamerkintä: tarjousta EI lähetetä sähköpostilla tai muuten. Tarjouksella on oltava
    vastaanottaja (customer_org_id): oletus projektin ainoa jako; usean jaon projektilla → 422 CUSTOMER_REQUIRED."""
    return _act("send", project_id, quotation_id, ctx, db, customer_org_id=body.customer_org_id)


@router.post("/{quotation_id}/accept")
def accept(project_id: str, quotation_id: str, body: DecisionIn = Body(default_factory=DecisionIn),
           ctx: Ctx = Depends(require_owner), db: Session = Depends(get_db)):
    """Hyväksyntä vain omistajalta, reviewed/sent-tilasta ja vain jos tarjous vastaa projektin nykyistä mallia.
    Esimerkkihintoja sisältävä tarjous vaatii acknowledge_example_prices=true (muuten 409 EXAMPLE_PRICES)."""
    return _act("accept", project_id, quotation_id, ctx, db, body.note, body.acknowledge_example_prices)


@router.post("/{quotation_id}/reject")
def reject(project_id: str, quotation_id: str, body: DecisionIn = Body(default_factory=DecisionIn),
           ctx: Ctx = Depends(require_owner), db: Session = Depends(get_db)):
    return _act("reject", project_id, quotation_id, ctx, db, body.note)


def _safe(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9_-]+", "_", name).strip("_")[:60] or "projekti"


@router.get("/{quotation_id}/pdf")
def quotation_pdf_export(project_id: str, quotation_id: str, variant: Optional[str] = Query(None),
                         lang: Optional[Literal["fi", "sv", "en", "de"]] = Query(None, description="Dokumentin kieli (oletus: käyttäjän kieli, vaihe 5)"),
                         ctx: Ctx = Depends(get_ctx), db: Session = Depends(get_db)):
    v = qs.resolve_variant(ctx, variant)
    p = svc.get_project(db, ctx, project_id)
    q = qs.load(db, ctx, p, quotation_id)
    if not qs.visible_to(ctx, q):
        raise not_found("Tarjousta")
    customer = db.scalar(select(Customer.name).where(Customer.id == p.customer_id,
                                                     Customer.organization_id == ctx.org_id)) if p.customer_id else None
    with heavy_compute():
        body = quotation_pdf(view=qs.view_json(q, v, qs.current_hash(db, p)), project_name=p.name, customer_label=customer,
                             lang=ctx.lang)
    kind = f"quotation-{v}.pdf"
    filename = f"{_safe(p.name)}_{q.number}_{v}.pdf"
    sha = hashlib.sha256(body).hexdigest()
    seen = db.scalar(select(Document.id).where(Document.project_id == p.id, Document.version == q.version,
                                               Document.kind == kind, Document.sha256 == sha,
                                               Document.created_by == ctx.user_id).limit(1))
    if seen is None:
        db.add(Document(organization_id=ctx.org_id, project_id=p.id, version=q.version, kind=kind, filename=filename,
                        content_type="application/pdf", size_bytes=len(body), sha256=sha, created_by=ctx.user_id))
        audit(db, ctx, "quotation.pdf", "quotation", str(q.id), {"variant": v, "number": q.number, "bytes": len(body)})
        db.commit()
    return Response(content=body, media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="{filename}"',
                             "X-Project-Version": str(q.version), "Cache-Control": "no-store"})
