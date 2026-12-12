from __future__ import annotations

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from ..auth import Ctx, authenticate, create_token, get_ctx
from ..db import get_db
from ..services.audit import audit

router = APIRouter(prefix="/api/auth", tags=["auth"])


class LoginIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: str = Field(min_length=3, max_length=320)
    password: str = Field(min_length=1, max_length=500)


def _me(user, org, role) -> dict:
    return {"user": {"id": str(user.id), "email": user.email, "name": user.display_name},
            "organization": {"id": str(org.id), "name": org.name}, "role": role}


@router.post("/login")
def login(body: LoginIn, db: Session = Depends(get_db)):
    user, org, role = authenticate(db, body.email, body.password)
    ctx = Ctx(user=user, org=org, role=role)
    audit(db, ctx, "auth.login", "user", str(user.id))
    db.commit()
    return {"token": create_token(user.id, org.id), "token_type": "bearer", **_me(user, org, role)}


@router.get("/me")
def me(ctx: Ctx = Depends(get_ctx)):
    return _me(ctx.user, ctx.org, ctx.role)
