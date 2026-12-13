"""Projektit, versiot, undo/redo, työkalut ja chat (docs/API.md)."""
from __future__ import annotations

import uuid
from typing import Any, Literal, Optional

from fastapi import APIRouter, Body, Depends, Path, Query
from logengine.ops import ToolError
from pydantic import Field, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import intl_validation as iv
from ..auth import Ctx, get_ctx, require_editor, require_owner
from ..db import get_db
from ..db.models import Customer, Order, Project, ProjectVersion, PurchaseOrder, Quotation, ToolEvent
from ..errors import ApiError, not_found
from ..services import chat as chat_svc
from ..services import engine as eng
from ..services import intl as isvc
from ..services import projects as svc
from ..services.audit import audit
from ..validation import In, Name

router = APIRouter(prefix="/api", tags=["projects"])


class ProjectIn(In):
    name: Name
    template: Literal["test_building", "empty"] = "test_building"
    from_template: Optional[str] = Field(None, max_length=60, description="Pohjamallin id (GET /api/templates)")
    template_params: Optional[dict[str, Any]] = Field(None, description="create_from_template-työkalun parametrit")
    customer_id: Optional[uuid.UUID] = None
    country: Optional[str] = Field(None, min_length=2, max_length=2, description="Tontin sijaintimaa (ISO 3166-1 alpha-2); "
                                   "oletus organisaation maa. Tarjouksen ALV ja valuutta tulevat maaprofiilista.")

    @field_validator("country")
    @classmethod
    def _c(cls, v):
        return iv.check_country(v)


class ProjectPatch(In):
    name: Optional[Name] = None
    customer_id: Optional[uuid.UUID] = None
    country: Optional[str] = Field(None, min_length=2, max_length=2)

    @field_validator("country")
    @classmethod
    def _c(cls, v):
        return iv.check_country(v)


class ChatIn(In):
    message: str = Field(min_length=1, max_length=4000)


MAX_VERSION = 2**31 - 1
VersionPath = Path(ge=-MAX_VERSION - 1, le=MAX_VERSION, description="Versionumero (int32; olematon → 404)")


def _customer_ok(db: Session, ctx: Ctx, cid: Optional[uuid.UUID]) -> None:
    if cid is not None and db.scalar(select(Customer.id).where(Customer.id == cid,
                                                               Customer.organization_id == ctx.org_id)) is None:
        raise not_found("Asiakasta")


@router.get("/projects")
def list_projects(ctx: Ctx = Depends(get_ctx), db: Session = Depends(get_db)):
    rows = db.execute(select(Project, ProjectVersion.status)
                      .join(ProjectVersion, (ProjectVersion.project_id == Project.id)
                            & (ProjectVersion.version == Project.current_version))
                      .where(Project.organization_id == ctx.org_id, Project.source == "app")
                      .order_by(Project.updated_at.desc(), Project.id)).all()
    return [svc.project_json(p, st) for p, st in rows]


@router.post("/projects", status_code=201)
def create_project(body: ProjectIn, ctx: Ctx = Depends(require_editor), db: Session = Depends(get_db)):
    _customer_ok(db, ctx, body.customer_id)
    country = isvc.require_country(body.country)
    if body.from_template is None:
        if body.template_params:
            raise ApiError(422, "VALIDATION_ERROR", "template_params vaatii from_template-kentän.")
        p, pv = svc.create_project(db, ctx, body.name, body.template, body.customer_id)
        p.country = country
    else:
        if "template" in body.model_fields_set and body.template != "empty":
            raise ApiError(422, "VALIDATION_ERROR", "from_template ei yhdisty template-arvoon "
                                                    f"'{body.template}'; jätä template pois tai käytä 'empty'.")
        # Uusi projekti tyhjästä + create_from_template samassa transaktiossa (ei ylikirjoita mitään olemassa olevaa).
        p, _ = svc.create_project(db, ctx, body.name, "empty", body.customer_id)
        p.country = country
        try:
            svc.run_tool(db, ctx, str(p.id), "create_from_template",
                         {"name": body.name, **(body.template_params or {}), "template_id": body.from_template}, source="ui")
        except BaseException:
            db.rollback()
            raise
        pv = svc.version_row(db, p)
    db.commit()
    db.refresh(p)
    return svc.project_json(p, pv.status)


def _detail(db: Session, ctx: Ctx, p: Project) -> dict[str, Any]:
    pv = svc.version_row(db, p)
    return {"project": svc.project_json(p, pv.status), "spec": pv.spec, "version": pv.version,
            "role": ctx.role, **svc.undo_redo_state(db, p)}


@router.get("/projects/{project_id}")
def get_project(project_id: str, ctx: Ctx = Depends(get_ctx), db: Session = Depends(get_db)):
    return _detail(db, ctx, svc.get_project(db, ctx, project_id))


@router.patch("/projects/{project_id}")
def patch_project(project_id: str, body: ProjectPatch, ctx: Ctx = Depends(require_editor),
                  db: Session = Depends(get_db)):
    p = svc.get_project(db, ctx, project_id, for_update=True)
    upd = body.model_dump(exclude_unset=True)
    if "customer_id" in upd:
        _customer_ok(db, ctx, body.customer_id)
        p.customer_id = body.customer_id
    if body.name is not None:
        p.name = body.name
    if "country" in upd:
        p.country = isvc.require_country(body.country)       # null = takaisin organisaation maahan
    audit(db, ctx, "project.update", "project", str(p.id), {k: str(v) for k, v in upd.items()})
    db.commit()
    db.refresh(p)
    return _detail(db, ctx, p)


@router.delete("/projects/{project_id}", status_code=204)
def delete_project(project_id: str, ctx: Ctx = Depends(require_owner), db: Session = Depends(get_db)):
    p = svc.get_project(db, ctx, project_id, for_update=True)
    if db.scalar(select(Order.id).where(Order.project_id == p.id).limit(1)) is not None:
        raise ApiError(409, "PROJECT_HAS_ORDERS", "Projektilla on tilauksia, joten sitä ei voi poistaa.")
    audit(db, ctx, "project.delete", "project", str(p.id), {"name": p.name})
    db.delete(p)
    db.commit()


@router.get("/projects/{project_id}/model")
def get_model(project_id: str, ctx: Ctx = Depends(get_ctx), db: Session = Depends(get_db)):
    p = svc.get_project(db, ctx, project_id)
    return eng.model_for(svc.spec_of(svc.version_row(db, p))).model_dump(mode="json")


@router.get("/projects/{project_id}/materials")
def get_materials(project_id: str, kerf_mm: Optional[float] = Query(None, ge=0, le=20),
                  end_allowance_mm: Optional[float] = Query(None, ge=0, le=500),
                  stock_length_mm: Optional[float] = Query(None, ge=1000, le=20000),
                  ctx: Ctx = Depends(get_ctx), db: Session = Depends(get_db)):
    p = svc.get_project(db, ctx, project_id)
    spec = svc.spec_of(svc.version_row(db, p))
    model = eng.model_for(spec)
    params = eng.cutting_params({"kerf_mm": kerf_mm, "end_allowance_mm": end_allowance_mm,
                                 "stock_length_mm": stock_length_mm})
    m = eng.materials_for(spec, model, eng.pricing(db, ctx.org_id, spec.manufacturer, p.country or ctx.org.country), params=params)
    if not ctx.can_see_internal:      # luottamusraja (P1): vain asiakashinta
        m = {**m, "costs": None if m["costs"] is None else svc._costs_summary(m["costs"], internal=False)}
    return {**m, "version": p.current_version}


@router.get("/projects/{project_id}/versions")
def list_versions(project_id: str, ctx: Ctx = Depends(get_ctx), db: Session = Depends(get_db)):
    p = svc.get_project(db, ctx, project_id)
    rows = db.execute(select(ProjectVersion, ToolEvent).outerjoin(ToolEvent, ToolEvent.id == ProjectVersion.event_id)
                      .where(ProjectVersion.project_id == p.id).order_by(ProjectVersion.version.desc())).all()
    return [{"version": v.version, "event_id": str(v.event_id) if v.event_id else None,
             "tool": e.tool if e else None, "kind": e.kind if e else None, "source": e.source if e else None,
             "summary": svc.redact_summary(ctx, e.tool, e.result_summary) if e else None, "undone": e.undone if e else False,
             "status": v.status, "spec_hash": v.spec_hash,
             "created_by": str(v.created_by) if v.created_by else None,
             "created_at": v.created_at.isoformat() if v.created_at else None,
             "current": v.version == p.current_version} for v, e in rows]


@router.get("/projects/{project_id}/versions/{version}")
def get_version(project_id: str, version: int = VersionPath, ctx: Ctx = Depends(get_ctx), db: Session = Depends(get_db)):
    p = svc.get_project(db, ctx, project_id)
    pv = svc.version_row(db, p, version)
    return {"version": pv.version, "spec": pv.spec, "spec_hash": pv.spec_hash, "status": pv.status,
            "created_at": pv.created_at.isoformat() if pv.created_at else None}


@router.post("/projects/{project_id}/versions/{version}/restore")
def restore_version(project_id: str, version: int = VersionPath, ctx: Ctx = Depends(require_editor),
                    db: Session = Depends(get_db)):
    res = svc.restore_version(db, ctx, project_id, version)
    db.commit()
    return res


@router.get("/projects/{project_id}/events")
def list_events(project_id: str, limit: int = Query(100, ge=1, le=1000), ctx: Ctx = Depends(get_ctx),
                db: Session = Depends(get_db)):
    p = svc.get_project(db, ctx, project_id)
    evs = db.scalars(select(ToolEvent).where(ToolEvent.project_id == p.id).order_by(ToolEvent.seq.desc())
                     .limit(limit)).all()
    return [{"id": str(e.id), "seq": e.seq, "tool": e.tool, "kind": e.kind, "source": e.source,
             "args": svc.redact_args(ctx, e.args), "summary": svc.redact_summary(ctx, e.tool, e.result_summary), "changed_paths": e.changed_paths, "version_before": e.version_before,
             "version_after": e.version_after, "undone": e.undone, "redoable": e.redoable,
             "target_event_id": str(e.target_event_id) if e.target_event_id else None,
             "user_id": str(e.user_id) if e.user_id else None,
             "created_at": e.created_at.isoformat() if e.created_at else None} for e in evs]


@router.post("/projects/{project_id}/undo")
def undo(project_id: str, ctx: Ctx = Depends(require_editor), db: Session = Depends(get_db)):
    res = svc.undo(db, ctx, project_id)
    db.commit()
    return res


@router.post("/projects/{project_id}/redo")
def redo(project_id: str, ctx: Ctx = Depends(require_editor), db: Session = Depends(get_db)):
    res = svc.redo(db, ctx, project_id)
    db.commit()
    return res


@router.post("/projects/{project_id}/tools/{tool_name}")
def call_tool(project_id: str, tool_name: str, args: Optional[dict[str, Any]] = Body(None),
              ctx: Ctx = Depends(require_editor), db: Session = Depends(get_db)):
    try:
        res = svc.run_tool(db, ctx, project_id, tool_name, args, source="ui")
    except ToolError as e:
        if e.code in svc.KEEP_AUDIT_CODES:
            db.commit()
        raise
    db.commit()
    return res


@router.post("/projects/{project_id}/chat")
def chat(project_id: str, body: ChatIn, ctx: Ctx = Depends(require_editor), db: Session = Depends(get_db)):
    res = chat_svc.chat(db, ctx, project_id, body.message)
    db.commit()
    return res


@router.get("/projects/{project_id}/chat")
def chat_history(project_id: str, ctx: Ctx = Depends(get_ctx), db: Session = Depends(get_db)):
    from ..db.models import AIConversation
    p = svc.get_project(db, ctx, project_id)
    conv = db.scalar(select(AIConversation).where(AIConversation.project_id == p.id,
                                                  AIConversation.user_id == ctx.user_id))
    return {"messages": conv.messages if conv else []}


def _po_json(po: PurchaseOrder) -> dict[str, Any]:
    return {"id": str(po.id), "project_id": str(po.project_id), "number": po.number, "version": po.version,
            "supplier": po.supplier, "status": po.status, "sent": po.status == "sent",
            "sent_at": po.sent_at.isoformat() if po.sent_at else None,
            "total_volume_m3": float(po.total_volume_m3), "data": po.data, "created_at": po.created_at.isoformat(),
            "approved_at": po.approved_at.isoformat() if po.approved_at else None,
            "approved_by": str(po.approved_by) if po.approved_by else None}


@router.get("/projects/{project_id}/purchase-orders")
def list_purchase_orders(project_id: str, ctx: Ctx = Depends(get_ctx), db: Session = Depends(get_db)):
    p = svc.get_project(db, ctx, project_id)
    pos = db.scalars(select(PurchaseOrder).where(PurchaseOrder.project_id == p.id,
                                                 PurchaseOrder.organization_id == ctx.org_id)
                     .order_by(PurchaseOrder.created_at.desc())).all()
    return [_po_json(po) for po in pos]


@router.post("/purchase-orders/{po_id}/approve")
def approve_purchase_order(po_id: str, ctx: Ctx = Depends(require_owner), db: Session = Depends(get_db)):
    """Sisäinen hyväksyntä. EI lähetä tilausta valmistajalle (lähetys ei ole MVP:ssä)."""
    from datetime import datetime, timezone
    try:
        pid = uuid.UUID(po_id)
    except ValueError:
        raise not_found("Tilausluonnosta") from None
    po = db.scalar(select(PurchaseOrder).where(PurchaseOrder.id == pid, PurchaseOrder.organization_id == ctx.org_id)
                   .with_for_update().execution_options(populate_existing=True))
    if po is None:
        raise not_found("Tilausluonnosta")
    if po.status in ("approved", "sent"):
        raise ApiError(409, "INVALID_STATE", "Tilausluonnos on jo hyväksytty.")
    # BUG-008: hyväksyntä vain, jos luonnos vastaa projektin nykyistä versiota (CLAUDE.md §14)
    project = db.scalar(select(Project).where(Project.id == po.project_id, Project.organization_id == ctx.org_id))
    cur = svc.version_row(db, project) if project is not None else None
    if po.status == "stale" or cur is None or po.version != cur.version or (po.data or {}).get("spec_hash") != cur.spec_hash:
        if po.status == "draft":
            po.status = "stale"
            db.commit()
        raise ApiError(409, "STALE", "Tilausluonnos on vanhentunut: suunnitelma on muuttunut luonnoksen jälkeen. "
                                     "Luo uusi tilausluonnos nykyisestä versiosta.",
                       details={"purchase_order_version": po.version,
                                "current_version": cur.version if cur is not None else None})
    po.status, po.approved_by, po.approved_at = "approved", ctx.user_id, datetime.now(timezone.utc)
    audit(db, ctx, "purchase_order.approve", "purchase_order", str(po.id), {"number": po.number})
    db.commit()
    return _po_json(po)
