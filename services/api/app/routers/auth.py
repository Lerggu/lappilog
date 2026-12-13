from __future__ import annotations

import hashlib

from fastapi import APIRouter, Depends, Request
from pydantic import Field
from sqlalchemy.orm import Session

from ..config import get_settings
from ..auth import Ctx, authenticate, create_token, get_ctx
from ..db import get_db
from ..db.models import AuditLog
from ..errors import ApiError
from ..ratelimit import login_limiter
from ..services.audit import audit
from ..validation import In

router = APIRouter(prefix="/api/auth", tags=["auth"])


class LoginIn(In):
    email: str = Field(min_length=3, max_length=320)
    password: str = Field(min_length=1, max_length=500)


def _me(user, org, role) -> dict:
    return {"user": {"id": str(user.id), "email": user.email, "name": user.display_name,
                     "email_verified": bool(user.email_verified)},
            "organization": {"id": str(org.id), "name": org.name}, "role": role}


def _client_ip(request: Request) -> str:
    """SEC-036: asiakkaan osoite. X-Forwarded-For-ketjusta luotetaan vain luotettujen proxyjen lisäämään osaan:
    ketjun lopusta `TRUSTED_PROXY_HOPS`:s osoite (ingress lisää yhteyden vastapään osoitteen loppuun; vasemmanpuoleiset
    arvot ovat asiakkaan hallussa ja huijattavissa). 0 = ei luoteta otsakkeeseen (suora yhteys)."""
    hops = get_settings().TRUSTED_PROXY_HOPS
    direct = request.client.host if request.client else "unknown"
    if hops <= 0:
        return direct[:64]
    parts = [x.strip() for x in request.headers.get("x-forwarded-for", "").split(",") if x.strip()]
    if len(parts) >= hops:
        return parts[-hops][:64]
    return direct[:64]


@router.post("/login")
def login(body: LoginIn, request: Request, db: Session = Depends(get_db)):
    email = body.email.strip().lower()
    ip = _client_ip(request)
    login_limiter.check(email, ip)
    try:
        user, org, role = authenticate(db, email, body.password)
    except ApiError as e:
        if e.status_code == 401:
            locked = login_limiter.failed(email, ip)
            # SEC-004/SEC-016: epäonnistunut kirjautuminen audit-lokiin (sähköposti tiivisteenä, ei salasanaa)
            db.rollback()
            db.add(AuditLog(organization_id=None, user_id=None, action="auth.login_failed", entity_type="user",
                            data={"email_sha256": hashlib.sha256(email.encode()).hexdigest(), "ip": ip,
                                  "locked": locked}))
            db.commit()
        raise
    login_limiter.succeeded(email)
    ctx = Ctx(user=user, org=org, role=role)
    audit(db, ctx, "auth.login", "user", str(user.id), {"ip": ip})
    db.commit()
    return {"token": create_token(user.id, org.id), "token_type": "bearer", **_me(user, org, role)}


@router.get("/me")
def me(ctx: Ctx = Depends(get_ctx)):
    return _me(ctx.user, ctx.org, ctx.role)
