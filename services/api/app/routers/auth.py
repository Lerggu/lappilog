from __future__ import annotations

import hashlib
from typing import Annotated, Literal, Optional

from fastapi import APIRouter, Depends, Request
from pydantic import Field, StringConstraints
from sqlalchemy.orm import Session

from ..config import get_settings
from sqlalchemy import select

from ..auth import Ctx, authenticate, create_token, get_ctx
from ..db.models import Membership, Organization, User
from ..db import get_db
from ..db.models import AuditLog
from ..errors import ApiError
from ..i18n import resolve_language
from ..ratelimit import login_limiter
from ..services.audit import audit
from ..validation import In

router = APIRouter(prefix="/api/auth", tags=["auth"])


class LoginIn(In):
    email: str = Field(min_length=3, max_length=320)
    password: str = Field(min_length=1, max_length=500)


def _me(user, org, role, lang: Optional[str] = None) -> dict:
    """`user.language` = käyttäjän oma asetus (null = automaattinen); `lang` = tämän pyynnön tehokas kieli
    (käyttäjä > Accept-Language > organisaatio > fi); `organization.country/language` vaihe 5."""
    return {"user": {"id": str(user.id), "email": user.email, "name": user.display_name,
                     "email_verified": bool(user.email_verified), "language": user.language},
            "organization": {"id": str(org.id), "name": org.name, "country": org.country, "language": org.language,
                             "kind": org.kind},
            "role": role, "lang": lang or resolve_language(user_lang=user.language, org_lang=org.language)}


def _ip_key(ip: str) -> str:
    """BUG-050: rajoitusavain. IPv6 → /64-etuliite (yksi liittymä saa tyypillisesti /64), IPv4-mapped → IPv4;
    jäsentymätön arvo sellaisenaan."""
    import ipaddress
    try:
        a = ipaddress.ip_address(ip.strip("[]"))
    except ValueError:
        return ip
    if a.version == 6:
        if a.ipv4_mapped is not None:
            return str(a.ipv4_mapped)
        return str(ipaddress.ip_network(f"{a}/64", strict=False))
    return str(a)


def _client_ip(request: Request) -> str:
    """SEC-036: asiakkaan osoite. X-Forwarded-For-ketjusta luotetaan vain luotettujen proxyjen lisäämään osaan:
    ketjun lopusta `TRUSTED_PROXY_HOPS`:s osoite (ingress lisää yhteyden vastapään osoitteen loppuun; vasemmanpuoleiset
    arvot ovat asiakkaan hallussa ja huijattavissa). 0 = ei luoteta otsakkeeseen (suora yhteys)."""
    hops = get_settings().TRUSTED_PROXY_HOPS
    direct = request.client.host if request.client else "unknown"
    if hops <= 0:
        return _ip_key(direct[:64])
    parts = [x.strip() for x in request.headers.get("x-forwarded-for", "").split(",") if x.strip()]
    if len(parts) >= hops:
        return _ip_key(parts[-hops][:64])
    return _ip_key(direct[:64])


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
    lang = resolve_language(user_lang=user.language, accept_language=request.headers.get("accept-language"),
                            org_lang=org.language)
    return {"token": create_token(user.id, org.id), "token_type": "bearer", **_me(user, org, role, lang)}


@router.get("/demo")
def demo_info():
    """Kertoo käyttöliittymälle, onko salasanaton demokirjautuminen päällä (vain staging)."""
    st = get_settings()
    return {"enabled": bool(st.DEMO_AUTOLOGIN and st.APP_ENV != "production" and st.DEMO_AUTOLOGIN_EMAIL)}


@router.post("/demo-login")
def demo_login(request: Request, db: Session = Depends(get_db)):
    """Staging-demo ilman salasanaa (omistajan päätös 2026-12-13). Tuotannossa aina 404 (config-validaattori estää myös
    asetuksen). Kirjaa demo-käyttäjän (DEMO_AUTOLOGIN_EMAIL) sisään; kirjaus audit-lokiin."""
    st = get_settings()
    email = st.DEMO_AUTOLOGIN_EMAIL.strip().lower()
    if not st.DEMO_AUTOLOGIN or st.APP_ENV == "production" or not email:
        raise ApiError(404, "NOT_FOUND", "Ei löydy.")
    ip = _client_ip(request)
    login_limiter.check("demo:" + email, ip)
    from ..ratelimit import check_demo_login
    check_demo_login(ip)
    user = db.scalar(select(User).where(User.email == email))
    row = None if user is None or not user.is_active else db.execute(
        select(Membership, Organization).join(Organization, Organization.id == Membership.organization_id)
        .where(Membership.user_id == user.id).order_by(Membership.created_at, Membership.id)).first()
    if row is None:
        raise ApiError(404, "NOT_FOUND", "Ei löydy.")
    org, role = row[1], row[0].role
    ctx = Ctx(user=user, org=org, role=role)
    audit(db, ctx, "auth.demo_login", "user", str(user.id), {"ip": ip})
    db.commit()
    lang = resolve_language(user_lang=user.language, accept_language=request.headers.get("accept-language"),
                            org_lang=org.language)
    return {"token": create_token(user.id, org.id), "token_type": "bearer", **_me(user, org, role, lang)}


@router.get("/me")
def me(ctx: Ctx = Depends(get_ctx)):
    return _me(ctx.user, ctx.org, ctx.role, ctx.lang)


class MePatch(In):
    """Osittainen päivitys. `language: null` = automaattinen (Accept-Language / organisaation kieli)."""
    language: Optional[Literal["fi", "sv", "en", "de"]] = None
    name: Optional[Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]] = None


@router.patch("/me")
def patch_me(body: MePatch, request: Request, ctx: Ctx = Depends(get_ctx), db: Session = Depends(get_db)):
    from ..db.models import User
    user = db.get(User, ctx.user_id)
    if "language" in body.model_fields_set:
        user.language = body.language
    if body.name is not None:
        user.display_name = body.name
    audit(db, ctx, "user.update_profile", "user", str(user.id), {"fields": sorted(body.model_fields_set)})
    db.commit()
    lang = resolve_language(user_lang=user.language, accept_language=request.headers.get("accept-language"),
                            org_lang=ctx.org.language)
    return _me(user, ctx.org, ctx.role, lang)
