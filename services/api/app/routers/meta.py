"""Työkalurekisteri, skeemat, kirjasto, asiakkaat ja terveystarkistus."""
from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends
from logengine.model import BuildingSpec, CostBreakdown, CuttingPlan, GeneratedModel, Library
from logengine.ops import TOOLS
from pydantic import Field, field_validator
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from .. import API_VERSION
from ..auth import Ctx, get_ctx, require_editor
from ..db import get_db
from ..db.models import Customer
from ..errors import ApiError, not_found
from ..services import engine as eng
from ..services.audit import audit
from ..validation import In, Name, check_address

router = APIRouter(tags=["meta"])

SCHEMAS = {"BuildingSpec": BuildingSpec, "GeneratedModel": GeneratedModel, "CuttingPlan": CuttingPlan,
           "CostBreakdown": CostBreakdown, "Library": Library}


@router.get("/healthz")
def healthz(db: Session = Depends(get_db)):
    try:
        db.execute(text("select 1"))
        ok = True
    except Exception:
        ok = False
    if not ok:
        raise ApiError(503, "DB_UNAVAILABLE", "Tietokantaan ei saada yhteyttä.")
    return {"status": "ok", "version": API_VERSION, "db": "ok"}


@router.get("/api/tools")
def list_tools():
    return [{"name": t.name, "description": t.description, "input_schema": t.input_schema, "kind": t.kind}
            for t in TOOLS.values()]


@router.get("/api/schema/{name}")
def schema(name: str):
    if name in SCHEMAS:
        return SCHEMAS[name].model_json_schema()
    if name in TOOLS:
        return TOOLS[name].input_schema
    raise not_found(f"Skeemaa {name}")


@router.get("/api/library/{manufacturer}")
def library(manufacturer: str, ctx: Ctx = Depends(get_ctx)):
    return eng.library_raw(manufacturer)


class CustomerIn(In):
    name: Name
    email: Optional[str] = Field(None, max_length=320)
    phone: Optional[str] = Field(None, max_length=50)
    address: Optional[dict] = None

    @field_validator("address")
    @classmethod
    def _address(cls, v):
        return check_address(v)


def _cust(c: Customer) -> dict:
    return {"id": str(c.id), "name": c.name, "email": c.email, "phone": c.phone, "address": c.address,
            "created_at": c.created_at.isoformat() if c.created_at else None}


@router.get("/api/customers")
def list_customers(ctx: Ctx = Depends(get_ctx), db: Session = Depends(get_db)):
    return [_cust(c) for c in db.scalars(select(Customer).where(Customer.organization_id == ctx.org_id)
                                         .order_by(Customer.name)).all()]


@router.post("/api/customers", status_code=201)
def create_customer(body: CustomerIn, ctx: Ctx = Depends(require_editor), db: Session = Depends(get_db)):
    c = Customer(organization_id=ctx.org_id, **body.model_dump())
    db.add(c)
    db.flush()
    audit(db, ctx, "customer.create", "customer", str(c.id))
    db.commit()
    return _cust(c)
