"""Autentikointi: argon2-salasanatiivisteet ja JWT (HS256). Rooli luetaan jäsenyydestä jokaisella pyynnöllä."""
from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from fastapi import Depends, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from .config import get_settings
from .db import get_db
from .db.models import Membership, Organization, User
from .errors import ApiError, forbidden
from .i18n import resolve_language

_ph = PasswordHasher()
_DUMMY_HASH = _ph.hash("ei-kenenkaan-salasana")


def hash_password(pw: str) -> str:
    return _ph.hash(pw)


def verify_password(pw: str, hashed: str) -> bool:
    try:
        return _ph.verify(hashed, pw)
    except (VerificationError, InvalidHashError):
        return False


def create_token(user_id: uuid.UUID, org_id: uuid.UUID) -> str:
    s = get_settings()
    now = datetime.now(timezone.utc)
    payload = {"sub": str(user_id), "org": str(org_id), "iat": now, "exp": now + timedelta(minutes=s.JWT_TTL_MINUTES)}
    return jwt.encode(payload, s.JWT_SECRET, algorithm="HS256")


@dataclass
class Ctx:
    user: User
    org: Organization
    role: str
    lang: str = "fi"     # vaihe 5: pyynnön kieli (käyttäjän asetus > Accept-Language > organisaatio > fi)

    @property
    def user_id(self) -> uuid.UUID:
        return self.user.id

    @property
    def org_id(self) -> uuid.UUID:
        return self.org.id

    @property
    def can_edit(self) -> bool:
        return self.role in ("owner", "designer")

    @property
    def org_kind(self) -> str:
        return getattr(self.org, "kind", None) or "customer"

    @property
    def is_manufacturer(self) -> bool:
        return self.org_kind == "manufacturer"

    @property
    def is_reseller(self) -> bool:
        return self.org_kind == "reseller"

    @property
    def is_production_staff(self) -> bool:
        """Vaihe 4: valmistajan tuotantohenkilöstö (owner/designer + rooli production: luku, skannaus, laaduntarkastus)."""
        return self.is_manufacturer and self.role in ("owner", "designer", "production")

    @property
    def can_see_internal(self) -> bool:
        """Luottamusraja (pääagentin päätös P1): sisäiset kustannukset/kate vain valmistajaorganisaation owner/designer-roolille.
        Viewer-rooli ja asiakasorganisaatio (kind != manufacturer) saavat vain asiakashinnan."""
        return self.can_edit and getattr(self.org, "kind", None) == "manufacturer"


def _unauth(msg: str = "Kirjautuminen vaaditaan.") -> ApiError:
    e = ApiError(401, "UNAUTHORIZED", msg)
    e.headers = {"WWW-Authenticate": "Bearer"}
    return e


def authenticate(db: Session, email: str, password: str) -> tuple[User, Organization, str]:
    user = db.scalar(select(User).where(User.email == email.strip().lower()))
    if user is None:
        verify_password(password, _DUMMY_HASH)   # tasainen vasteaika
        raise _unauth("Virheellinen sähköposti tai salasana.")
    if not verify_password(password, user.password_hash) or not user.is_active:
        raise _unauth("Virheellinen sähköposti tai salasana.")
    row = db.execute(select(Membership, Organization).join(Organization, Organization.id == Membership.organization_id)
                     .where(Membership.user_id == user.id).order_by(Membership.created_at, Membership.id)).first()
    if row is None:
        raise forbidden("Käyttäjä ei kuulu mihinkään organisaatioon.")
    return user, row[1], row[0].role


def get_ctx(request: Request, db: Session = Depends(get_db)) -> Ctx:
    h = request.headers.get("authorization", "")
    if not h.lower().startswith("bearer "):
        raise _unauth()
    try:
        payload = jwt.decode(h[7:].strip(), get_settings().JWT_SECRET, algorithms=["HS256"],
                             options={"require": ["sub", "org", "exp"]})
        uid, oid = uuid.UUID(payload["sub"]), uuid.UUID(payload["org"])
    except (jwt.PyJWTError, ValueError, KeyError):
        raise _unauth("Istunto on vanhentunut tai virheellinen.") from None
    row = db.execute(select(User, Organization, Membership)
                     .join(Membership, Membership.user_id == User.id)
                     .join(Organization, Organization.id == Membership.organization_id)
                     .where(User.id == uid, Organization.id == oid)).first()
    if row is None or not row[0].is_active:
        raise _unauth("Istunto ei ole enää voimassa.")
    lang = resolve_language(explicit=request.query_params.get("lang"), user_lang=row[0].language,
                            accept_language=request.headers.get("accept-language"), org_lang=row[1].language)
    request.state.lang = lang
    return Ctx(user=row[0], org=row[1], role=row[2].role, lang=lang)


def require_editor(ctx: Ctx = Depends(get_ctx)) -> Ctx:
    if not ctx.can_edit:
        raise forbidden("Katselijan rooli ei voi muuttaa projekteja.")
    return ctx


def require_owner(ctx: Ctx = Depends(get_ctx)) -> Ctx:
    if ctx.role != "owner":
        raise forbidden("Toiminto vaatii omistajan roolin.")
    return ctx


def require_manufacturer_editor(ctx: Ctx = Depends(require_editor)) -> Ctx:
    """Valmistajaorganisaation owner/designer (vaihe 3: tarjousjono, tilaukset, toimitukset)."""
    if not ctx.is_manufacturer:
        raise forbidden("Toiminto on tarkoitettu valmistajaorganisaatiolle.")
    return ctx


def require_manufacturer_owner(ctx: Ctx = Depends(require_owner)) -> Ctx:
    if not ctx.is_manufacturer:
        raise forbidden("Toiminto on tarkoitettu valmistajaorganisaatiolle.")
    return ctx


def require_production_staff(ctx: Ctx = Depends(get_ctx)) -> Ctx:
    """Tuotannon luku, skannaus ja laaduntarkastus: valmistajan owner/designer/production."""
    if not ctx.is_production_staff:
        raise forbidden("Toiminto on tarkoitettu valmistajan tuotantohenkilöstölle.")
    return ctx
