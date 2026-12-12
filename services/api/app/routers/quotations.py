"""Tarjoukset (vaihe 2): luonti, muokkaus, tilakone, PDF. Ks. docs/API.md "Tarjoukset"."""
from __future__ import annotations

import hashlib
import re
from typing import Any, Optional

from fastapi import APIRouter, Body, Depends, Query
from fastapi.responses import Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..auth import Ctx, get_ctx, require_editor, require_owner
from ..db import get_db
from ..db.models import Customer, Document, Quotation
from ..exports.quotation_pdf import quotation_pdf
from ..quotation_schemas import DecisionIn, QuotationCreate, QuotationPatch
from ..ratelimit import heavy_compute
from ..services import engine as eng
from ..services import projects as svc
from ..services import quotations as qs
from ..services.audit import audit

router = APIRouter(prefix="/api/projects/{project_id}/quotations", tags=["quotations"])


@router.get("")
def list_quotations(project_id: str, variant: Optional[str] = Query(None), ctx: Ctx = Depends(get_ctx),
                    db: Session = Depends(get_db)):
    """Tarjoukset (uusin ensin). Oletus: sisäinen omistajalle/suunnittelijalle, asiakasversio katselijalle."""
    v = qs.resolve_variant(ctx, variant)
    p = svc.get_project(db, ctx, project_id)
    rows = db.scalars(select(Quotation).where(Quotation.project_id == p.id, Quotation.organization_id == ctx.org_id)
                      .order_by(Quotation.created_at.desc(), Quotation.number.desc())).all()
    changed = False
    for q in rows:
        changed |= qs.refresh_expiry(db, ctx, q)
    if changed:
        db.commit()
    return [qs.view_json(q, v) for q in rows]


@router.post("", status_code=201)
def create_quotation(project_id: str, body: QuotationCreate = Body(default_factory=QuotationCreate),
                     ctx: Ctx = Depends(require_editor), db: Session = Depends(get_db)):
    p = svc.get_project(db, ctx, project_id, for_update=True)
    pv = svc.version_row(db, p)
    spec = svc.spec_of(pv)
    model = eng.model_for(spec)
    q = qs.create_quotation(db, ctx, p, pv, spec, model, customer_name=body.customer_name, notes=body.notes,
                            internal_notes=body.internal_notes, valid_days=body.valid_days, terms=body.terms,
                            delivery_scope=body.delivery_scope, vat_pct=body.vat_pct, margin_pct=body.margin_pct,
                            extras=body.extras, manual_lines=body.manual_lines, supersedes_id=body.supersedes_id)
    db.commit()
    db.refresh(q)
    return qs.view_json(q, "internal")


@router.get("/{quotation_id}")
def get_quotation(project_id: str, quotation_id: str, variant: Optional[str] = Query(None),
                  ctx: Ctx = Depends(get_ctx), db: Session = Depends(get_db)):
    v = qs.resolve_variant(ctx, variant)
    p = svc.get_project(db, ctx, project_id)
    q = qs.load(db, ctx, p, quotation_id)
    if qs.refresh_expiry(db, ctx, q):
        db.commit()
    return qs.view_json(q, v)


@router.patch("/{quotation_id}")
def patch_quotation(project_id: str, quotation_id: str, body: QuotationPatch, ctx: Ctx = Depends(require_editor),
                    db: Session = Depends(get_db)):
    p = svc.get_project(db, ctx, project_id)
    q = qs.load(db, ctx, p, quotation_id, for_update=True)
    upd = {k: getattr(body, k) for k in body.model_fields_set}
    q = qs.update_quotation(db, ctx, p, q, upd)
    db.commit()
    db.refresh(q)
    return qs.view_json(q, "internal")


def _act(action: str, project_id: str, quotation_id: str, ctx: Ctx, db: Session, note: Optional[str] = None):
    p = svc.get_project(db, ctx, project_id)
    q = qs.load(db, ctx, p, quotation_id, for_update=True)
    q = qs.transition(db, ctx, p, q, action, note)
    db.commit()
    db.refresh(q)
    return qs.view_json(q, "internal")


@router.post("/{quotation_id}/review")
def review(project_id: str, quotation_id: str, ctx: Ctx = Depends(require_owner), db: Session = Depends(get_db)):
    """Sisäinen tarkastus (vain omistaja): draft → reviewed."""
    return _act("review", project_id, quotation_id, ctx, db)


@router.post("/{quotation_id}/send")
def send(project_id: str, quotation_id: str, ctx: Ctx = Depends(require_owner), db: Session = Depends(get_db)):
    """reviewed → sent. Vain tilamerkintä: tarjousta EI lähetetä sähköpostilla tai muuten."""
    return _act("send", project_id, quotation_id, ctx, db)


@router.post("/{quotation_id}/accept")
def accept(project_id: str, quotation_id: str, body: DecisionIn = Body(default_factory=DecisionIn),
           ctx: Ctx = Depends(require_editor), db: Session = Depends(get_db)):
    """Hyväksyntä vain reviewed/sent-tilasta ja vain jos tarjous vastaa projektin nykyistä versiota."""
    return _act("accept", project_id, quotation_id, ctx, db, body.note)


@router.post("/{quotation_id}/reject")
def reject(project_id: str, quotation_id: str, body: DecisionIn = Body(default_factory=DecisionIn),
           ctx: Ctx = Depends(require_editor), db: Session = Depends(get_db)):
    return _act("reject", project_id, quotation_id, ctx, db, body.note)


def _safe(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9_-]+", "_", name).strip("_")[:60] or "projekti"


@router.get("/{quotation_id}/pdf")
def quotation_pdf_export(project_id: str, quotation_id: str, variant: Optional[str] = Query(None),
                         ctx: Ctx = Depends(get_ctx), db: Session = Depends(get_db)):
    v = qs.resolve_variant(ctx, variant)
    p = svc.get_project(db, ctx, project_id)
    q = qs.load(db, ctx, p, quotation_id)
    if qs.refresh_expiry(db, ctx, q):
        db.commit()
    customer = db.scalar(select(Customer.name).where(Customer.id == p.customer_id,
                                                     Customer.organization_id == ctx.org_id)) if p.customer_id else None
    with heavy_compute():
        body = quotation_pdf(view=qs.view_json(q, v), project_name=p.name, customer_label=customer)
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
