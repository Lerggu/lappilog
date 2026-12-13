"""Asiakasportaali (vaihe 3): kutsut, projektijaot, portaalin pääsynhallinta ja kommentit. Ks. docs/PHASE3.md.

Luottamusraja: portaali käyttää aina asiakasserialisointia (quotations.view_json variant="customer"). Jako
(`project_shares`) on ainoa tapa, jolla toisen organisaation projekti avautuu; ei jakoa → 404.
"""
from __future__ import annotations

import hashlib
import re
import secrets
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any, Optional

from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..auth import Ctx, hash_password, verify_password
from ..config import get_settings
from ..db.models import (Customer, Membership, Organization, PortalInvitation, Project, ProjectComment, ProjectShare,
                         ProjectVersion, Quotation, ResellerAgreement, User)
from ..errors import ApiError, forbidden, not_found
from .audit import audit

EMAIL_RE = re.compile(r"^[^@\s]{1,64}@[^@\s]+\.[^@\s]{2,}$")
MIN_PASSWORD = 10
INVITE_DEFAULT_DAYS = 7
INVITE_MAX_DAYS = 30
WRITE_ROLES = ("customer", "owner", "designer")      # kommentti, tarjouspyyntö
DECIDE_ROLES = ("customer", "owner")                 # tarjouksen hyväksyntä/hylkäys portaalissa


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(d: Optional[datetime]) -> Optional[str]:
    return d.isoformat() if d else None


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def pct_str(v: Any) -> str:
    return format(Decimal(str(v)).quantize(Decimal("0.01")), "f")


def org_names(db: Session, ids: set[uuid.UUID]) -> dict[uuid.UUID, str]:
    """Joukkohaku (ei kyselyjä silmukassa)."""
    ids = {i for i in ids if i is not None}
    if not ids:
        return {}
    return {i: n for i, n in db.execute(select(Organization.id, Organization.name).where(Organization.id.in_(ids)))}


def org_email_verified(db: Session, org_ids: set[uuid.UUID]) -> dict[uuid.UUID, bool]:
    """SEC-035: organisaation jäsenten sähköpostit varmennettu (false jos yksikin jäsen on varmentamaton). Joukkohaku."""
    org_ids = {i for i in org_ids if i is not None}
    if not org_ids:
        return {}
    return {o: bool(v) for o, v in db.execute(
        select(Membership.organization_id, func.bool_and(User.email_verified))
        .join(User, User.id == Membership.user_id).where(Membership.organization_id.in_(org_ids))
        .group_by(Membership.organization_id))}


def user_email_verified(db: Session, user_ids: set[uuid.UUID]) -> dict[uuid.UUID, bool]:
    user_ids = {i for i in user_ids if i is not None}
    if not user_ids:
        return {}
    return {i: bool(v) for i, v in db.execute(select(User.id, User.email_verified).where(User.id.in_(user_ids)))}


# ------------------------------------------------------------------ kutsut

def invitation_status(inv: PortalInvitation) -> str:
    if inv.accepted_at is not None:
        return "accepted"
    if inv.revoked_at is not None:
        return "revoked"
    if inv.expires_at <= _now():
        return "expired"
    return "pending"


def invitation_json(inv: PortalInvitation, *, token: Optional[str] = None,
                    verified: Optional[dict[uuid.UUID, bool]] = None) -> dict[str, Any]:
    out = {"id": str(inv.id), "purpose": inv.purpose, "kind": inv.kind, "email": inv.email, "name": inv.name,
           "organization_name": inv.organization_name,
           "project_id": str(inv.project_id) if inv.project_id else None,
           "customer_id": str(inv.customer_id) if inv.customer_id else None,
           "target_org_id": str(inv.target_org_id) if inv.target_org_id else None,
           "commission_pct": pct_str(inv.commission_pct) if inv.commission_pct is not None else None,
           "status": invitation_status(inv), "expires_at": _iso(inv.expires_at), "created_at": _iso(inv.created_at),
           "accepted_at": _iso(inv.accepted_at), "created_org_id": str(inv.created_org_id) if inv.created_org_id else None}
    if inv.accepted_user_id is not None:
        # SEC-035: false = tili luotiin kutsulla eikä sähköpostia ole varmennettu ("sähköpostia ei vahvistettu")
        ev = (verified or {}).get(inv.accepted_user_id)
        out["account_email_verified"] = ev
        out["email_unverified_notice"] = "Sähköpostia ei vahvistettu" if ev is False else None
    if token is not None:       # vain luontivastauksessa; tallessa on vain tiiviste
        base = get_settings().PUBLIC_BASE_URL.rstrip("/")
        out["token"] = token
        out["link"] = f"{base}/invite/{token}"
    return out


def linked_customer_org(db: Session, ctx: Ctx, org_id: uuid.UUID) -> Optional[Organization]:
    """Asiakasorganisaatio, jonka kutsuja (ctx.org) on itse luonut hyväksytyllä kutsulla."""
    ok = db.scalar(select(PortalInvitation.id).where(
        PortalInvitation.organization_id == ctx.org_id, PortalInvitation.purpose == "customer",
        PortalInvitation.accepted_at.is_not(None), PortalInvitation.created_org_id == org_id).limit(1))
    if ok is None:
        return None
    return db.scalar(select(Organization).where(Organization.id == org_id, Organization.kind == "customer"))


def create_invitation(db: Session, ctx: Ctx, *, purpose: str, kind: str, email: str, name: Optional[str],
                      organization_name: Optional[str], project_id: Optional[uuid.UUID],
                      customer_id: Optional[uuid.UUID], target_org_id: Optional[uuid.UUID],
                      commission_pct: Optional[Decimal], expires_days: int) -> tuple[PortalInvitation, str]:
    from . import projects as psvc
    email = email.strip().lower()
    if not EMAIL_RE.match(email) or len(email) > 320:
        raise ApiError(422, "VALIDATION_ERROR", "Virheellinen sähköpostiosoite.")
    if not 1 <= expires_days <= INVITE_MAX_DAYS:
        raise ApiError(422, "VALIDATION_ERROR", f"expires_days on 1–{INVITE_MAX_DAYS}.")
    if purpose == "reseller":
        if not ctx.is_manufacturer or ctx.role != "owner":
            raise forbidden("Jälleenmyyjän kutsuminen vaatii valmistajaorganisaation omistajan roolin.")
        if not organization_name:
            raise ApiError(422, "VALIDATION_ERROR", "Jälleenmyyjän kutsu vaatii organization_name-kentän.")
        if commission_pct is None or not (Decimal(0) <= commission_pct <= Decimal(100)):
            raise ApiError(422, "VALIDATION_ERROR", "Jälleenmyyjän kutsu vaatii commission_pct-arvon 0–100.")
        if project_id or customer_id or target_org_id:
            raise ApiError(422, "VALIDATION_ERROR", "Jälleenmyyjän kutsuun ei liity projektia, asiakasta tai kohdeorganisaatiota.")
        kind = "organization"
    elif purpose == "production":
        if not ctx.is_manufacturer or ctx.role != "owner":
            raise forbidden("Tuotantokäyttäjän kutsuminen vaatii valmistajaorganisaation omistajan roolin.")
        if commission_pct is not None or project_id or customer_id or target_org_id or organization_name:
            raise ApiError(422, "VALIDATION_ERROR", "Tuotantokäyttäjän kutsuun ei liity provisiota, projektia, asiakasta "
                           "eikä organisaatiota.")
        kind = "individual"
    else:
        if not (ctx.is_manufacturer or ctx.is_reseller):
            raise forbidden("Asiakkaan voi kutsua valmistaja- tai jälleenmyyjäorganisaatio.")
        if commission_pct is not None:
            raise ApiError(422, "VALIDATION_ERROR", "commission_pct kuuluu vain jälleenmyyjän kutsuun.")
        if kind == "organization" and not organization_name and target_org_id is None:
            raise ApiError(422, "VALIDATION_ERROR", "Organisaatiokutsu vaatii organization_name-kentän.")
    if project_id is not None:
        psvc.get_project(db, ctx, str(project_id))          # 404 jos ei kutsujan projekti
    if customer_id is not None and db.scalar(select(Customer.id).where(
            Customer.id == customer_id, Customer.organization_id == ctx.org_id)) is None:
        raise not_found("Asiakasta")
    if target_org_id is not None:
        if linked_customer_org(db, ctx, target_org_id) is None:
            raise not_found("Asiakasorganisaatiota")
        kind = "organization"
    from ..ratelimit import check_invitation_rate
    check_invitation_rate(str(ctx.org_id))
    # Aiemmat avoimet kutsut samalle sähköpostille mitätöidään (yksi voimassa oleva kutsu kerrallaan).
    now = _now()
    for old in db.scalars(select(PortalInvitation).where(
            PortalInvitation.organization_id == ctx.org_id, PortalInvitation.email == email,
            PortalInvitation.accepted_at.is_(None), PortalInvitation.revoked_at.is_(None)).with_for_update().execution_options(populate_existing=True)):
        old.revoked_at = now
        audit(db, ctx, "invitation.revoke", "invitation", str(old.id), {"reason": "superseded"})
    token = secrets.token_urlsafe(32)
    inv = PortalInvitation(organization_id=ctx.org_id, invited_by=ctx.user_id, purpose=purpose, kind=kind, email=email,
                           name=name, organization_name=organization_name, project_id=project_id,
                           customer_id=customer_id, target_org_id=target_org_id, commission_pct=commission_pct,
                           token_hash=hash_token(token), expires_at=now + timedelta(days=expires_days))
    db.add(inv)
    db.flush()
    audit(db, ctx, "invitation.create", "invitation", str(inv.id),
          {"purpose": purpose, "kind": kind, "email_sha256": hashlib.sha256(email.encode()).hexdigest(),
           "project_id": str(project_id) if project_id else None, "expires_at": inv.expires_at.isoformat()})
    return inv, token


def revoke_invitation(db: Session, ctx: Ctx, invitation_id: str) -> PortalInvitation:
    try:
        iid = uuid.UUID(str(invitation_id))
    except ValueError:
        raise not_found("Kutsua") from None
    inv = db.scalar(select(PortalInvitation).where(PortalInvitation.id == iid,
                                                   PortalInvitation.organization_id == ctx.org_id).with_for_update().execution_options(populate_existing=True))
    if inv is None:
        raise not_found("Kutsua")
    st = invitation_status(inv)
    if st != "pending":
        raise ApiError(409, "INVALID_STATE", f"Kutsua ei voi peruuttaa tilassa '{st}'.", details={"status": st})
    inv.revoked_at = _now()
    audit(db, ctx, "invitation.revoke", "invitation", str(inv.id), {"reason": "manual"})
    return inv


def _load_invitation(db: Session, token: str, *, lock: bool) -> PortalInvitation:
    stmt = select(PortalInvitation).where(PortalInvitation.token_hash == hash_token(token))
    if lock:
        stmt = stmt.with_for_update().execution_options(populate_existing=True)
    inv = db.scalar(stmt)
    if inv is None:
        raise ApiError(404, "INVITATION_NOT_FOUND", "Kutsu ei kelpaa.")
    st = invitation_status(inv)
    if st == "accepted":
        raise ApiError(410, "INVITATION_USED", "Kutsu on jo käytetty.")
    if st == "revoked":
        raise ApiError(410, "INVITATION_REVOKED", "Kutsu on peruutettu.")
    if st == "expired":
        raise ApiError(410, "INVITATION_EXPIRED", "Kutsu on vanhentunut. Pyydä uusi kutsu.")
    return inv


def preview_invitation(db: Session, token: str) -> dict[str, Any]:
    inv = _load_invitation(db, token, lock=False)
    inviter = db.get(Organization, inv.organization_id)
    return {"purpose": inv.purpose, "kind": inv.kind, "email": inv.email, "name": inv.name,
            "organization_name": inv.organization_name, "invited_by_organization": inviter.name if inviter else None,
            "expires_at": _iso(inv.expires_at)}


def accept_invitation(db: Session, token: str, password: str, display_name: Optional[str],
                      ip: str = "unknown") -> tuple[User, Organization, str]:
    """Kertakäyttöinen: rivi lukitaan, tila tarkistetaan ja accepted_at asetetaan samassa transaktiossa.

    SEC-035: kutsun luonti ei paljasta, onko sähköpostilla tiliä. Uusi osoite → uusi tili (email_verified=false).
    Olemassa oleva osoite → hyväksyntä vaatii kirjautumisen kyseisen tilin salasanalla (väärä salasana → 401, sama
    kirjautumisrajoitin kuin /auth/login) ja liittää jäsenyyden vain, jos tili ei jo kuulu organisaatioon.
    BUG-026: samaa sähköpostia hyväksyvät rinnakkaiset kutsut sarjoitetaan advisory-lukolla; uniikkirikko → 409."""
    from ..ratelimit import login_limiter
    if len(password) < MIN_PASSWORD:
        raise ApiError(422, "VALIDATION_ERROR", f"Salasanan vähimmäispituus on {MIN_PASSWORD} merkkiä.")
    inv = _load_invitation(db, token, lock=True)
    inviter = db.get(Organization, inv.organization_id)
    if inviter is None:
        raise ApiError(404, "INVITATION_NOT_FOUND", "Kutsu ei kelpaa.")
    db.execute(text("select pg_advisory_xact_lock(hashtext(:e))"), {"e": inv.email})
    existing = db.scalar(select(User).where(User.email == inv.email))
    if existing is not None:
        login_limiter.check(inv.email, ip)
        if not existing.is_active or not verify_password(password, existing.password_hash):
            login_limiter.failed(inv.email, ip)
            raise ApiError(401, "INVITATION_CANNOT_ACCEPT", "Kutsua ei voi hyväksyä annetuilla tiedoilla.")
        login_limiter.succeeded(inv.email)
        if db.scalar(select(Membership.id).where(Membership.user_id == existing.id).limit(1)) is not None:
            raise ApiError(409, "ACCOUNT_IN_ORGANIZATION",
                           "Tilisi kuuluu jo toiseen organisaatioon, eikä monen organisaation jäsenyyttä tueta vielä. "
                           "Käytä kutsuun toista sähköpostiosoitetta tai pyydä kutsujaa luomaan uusi kutsu.")
        user = existing
    else:
        name = (display_name or inv.name or inv.email.split("@")[0]).strip()[:200] or "Käyttäjä"
        user = User(email=inv.email, password_hash=hash_password(password), display_name=name, email_verified=False)
        try:
            with db.begin_nested():
                db.add(user)
                db.flush()
        except IntegrityError:
            raise ApiError(409, "ACCEPT_CONFLICT", "Kutsua ei voitu hyväksyä juuri nyt; yritä hetken kuluttua uudelleen.") from None
    name = user.display_name or "Käyttäjä"
    if inv.purpose == "production":
        org = inviter          # tuotantokäyttäjä liitetään kutsujan (valmistajan) organisaatioon
    elif inv.target_org_id is not None:
        org = db.get(Organization, inv.target_org_id)
        if org is None or org.kind != "customer":
            raise ApiError(410, "INVITATION_REVOKED", "Kutsun kohdeorganisaatio ei ole enää käytettävissä.")
    else:
        org = Organization(name=(inv.organization_name or name)[:200],
                           kind="reseller" if inv.purpose == "reseller" else "customer")
        db.add(org)
        db.flush()
    role = {"reseller": "owner", "production": "production"}.get(inv.purpose, "customer")
    db.add(Membership(user_id=user.id, organization_id=org.id, role=role))
    if inv.purpose == "reseller":
        db.add(ResellerAgreement(manufacturer_org_id=inv.organization_id, reseller_org_id=org.id,
                                 commission_pct=inv.commission_pct, active=True, created_by=inv.invited_by))
    if inv.project_id is not None:
        project = db.scalar(select(Project).where(Project.id == inv.project_id,
                                                  Project.organization_id == inv.organization_id))
        if project is not None:
            _upsert_share(db, project, org.id, inv.invited_by)
    now = _now()
    inv.accepted_at, inv.accepted_user_id, inv.created_org_id = now, user.id, org.id
    db.flush()
    audit(db, Ctx(user=user, org=inviter, role=role), "invitation.accept", "invitation", str(inv.id),
          {"purpose": inv.purpose, "created_org_id": str(org.id), "user_id": str(user.id),
           "project_id": str(inv.project_id) if inv.project_id else None,
           "existing_account": existing is not None, "email_verified": bool(user.email_verified)})
    return user, org, role


# ------------------------------------------------------------------ jaot

def _upsert_share(db: Session, project: Project, customer_org_id: uuid.UUID, by: Optional[uuid.UUID]) -> tuple[ProjectShare, bool]:
    sh = db.scalar(select(ProjectShare).where(ProjectShare.project_id == project.id,
                                              ProjectShare.customer_org_id == customer_org_id).with_for_update().execution_options(populate_existing=True))
    if sh is None:
        sh = ProjectShare(project_id=project.id, owner_org_id=project.organization_id,
                          customer_org_id=customer_org_id, role="customer", shared_by=by)
        db.add(sh)
        db.flush()
        _adopt_unaddressed(db, project, customer_org_id)
        return sh, True
    created = sh.revoked_at is not None
    if created:
        sh.revoked_at, sh.shared_by, sh.created_at = None, by, _now()
        db.flush()
        _adopt_unaddressed(db, project, customer_org_id)
    return sh, created


def _adopt_unaddressed(db: Session, project: Project, customer_org_id: uuid.UUID) -> None:
    """BUG-023: jos tämä on projektin ainoa aktiivinen jako, osoittamattomat tarjoukset ja kommentit (customer_org_id
    NULL) osoitetaan sille. Usean jaon projektilla vastaanottaja valitaan erikseen."""
    others = db.scalar(select(func.count()).select_from(ProjectShare).where(
        ProjectShare.project_id == project.id, ProjectShare.revoked_at.is_(None),
        ProjectShare.customer_org_id != customer_org_id)) or 0
    if others:
        return
    for model in (Quotation, ProjectComment):
        db.execute(model.__table__.update().where(model.__table__.c.project_id == project.id,
                                                  model.__table__.c.customer_org_id.is_(None))
                   .values(customer_org_id=customer_org_id))


def active_share_orgs(db: Session, project_id: uuid.UUID) -> list[uuid.UUID]:
    return list(db.scalars(select(ProjectShare.customer_org_id).where(
        ProjectShare.project_id == project_id, ProjectShare.revoked_at.is_(None))
        .order_by(ProjectShare.created_at, ProjectShare.id).limit(1000)))


def resolve_customer_org(db: Session, project: Project, customer_org_id: Optional[uuid.UUID], *,
                         required: bool = False, what: str = "vastaanottaja") -> Optional[uuid.UUID]:
    """BUG-023: asiakasorganisaatio, jolle tarjous/kommentti osoitetaan. Annettu → oltava projektin aktiivinen jako;
    muuten ainoa aktiivinen jako; usea jako ilman valintaa → 422 CUSTOMER_REQUIRED (required=True) tai None."""
    orgs = active_share_orgs(db, project.id)
    if customer_org_id is not None:
        if customer_org_id not in orgs:
            raise ApiError(422, "VALIDATION_ERROR", "customer_org_id ei ole projektin aktiivinen jako.")
        return customer_org_id
    if len(orgs) == 1:
        return orgs[0]
    if len(orgs) > 1 and required:
        raise ApiError(422, "CUSTOMER_REQUIRED",
                       f"Projekti on jaettu usealle asiakasorganisaatiolle: anna customer_org_id ({what}).",
                       details={"customer_org_ids": [str(o) for o in orgs]})
    return None


def share_project(db: Session, ctx: Ctx, project: Project, customer_org_id: uuid.UUID) -> ProjectShare:
    if not (ctx.is_manufacturer or ctx.is_reseller):
        raise forbidden("Projektin jakaminen vaatii valmistaja- tai jälleenmyyjäorganisaation.")
    if linked_customer_org(db, ctx, customer_org_id) is None:
        raise not_found("Asiakasorganisaatiota")
    sh, _ = _upsert_share(db, project, customer_org_id, ctx.user_id)
    audit(db, ctx, "share.create", "project", str(project.id), {"customer_org_id": str(customer_org_id),
                                                               "share_id": str(sh.id)})
    return sh


def revoke_share(db: Session, ctx: Ctx, project: Project, share_id: str) -> ProjectShare:
    try:
        sid = uuid.UUID(str(share_id))
    except ValueError:
        raise not_found("Jakoa") from None
    sh = db.scalar(select(ProjectShare).where(ProjectShare.id == sid, ProjectShare.project_id == project.id,
                                              ProjectShare.owner_org_id == ctx.org_id).with_for_update().execution_options(populate_existing=True))
    if sh is None or sh.revoked_at is not None:
        raise not_found("Jakoa")
    sh.revoked_at = _now()
    audit(db, ctx, "share.revoke", "project", str(project.id), {"customer_org_id": str(sh.customer_org_id),
                                                               "share_id": str(sh.id)})
    return sh


def share_json(sh: ProjectShare, names: dict[uuid.UUID, str],
               verified: Optional[dict[uuid.UUID, bool]] = None) -> dict[str, Any]:
    ev = (verified or {}).get(sh.customer_org_id)
    return {"id": str(sh.id), "project_id": str(sh.project_id), "customer_org_id": str(sh.customer_org_id),
            "customer_organization": names.get(sh.customer_org_id), "role": sh.role,
            "customer_email_verified": ev,
            "customer_email_unverified_notice": "Sähköpostia ei vahvistettu" if ev is False else None,
            "created_at": _iso(sh.created_at), "revoked_at": _iso(sh.revoked_at)}


# ------------------------------------------------------------------ portaalin pääsy

@dataclass
class PortalAccess:
    project: Project
    share: ProjectShare
    owner_org: Organization
    owner_ctx: Ctx          # projektin omistajaorganisaation konteksti toimijana portaalin käyttäjä (rooli customer)


def portal_access(db: Session, ctx: Ctx, project_id: str, need: str = "read", *, lock: bool = False) -> PortalAccess:
    """Projekti vain, jos se on jaettu kutsujan organisaatiolle. Muuten 404. need: read | write | decide."""
    try:
        pid = uuid.UUID(str(project_id))
    except ValueError:
        raise not_found("Projektia") from None
    sh = db.scalar(select(ProjectShare).where(ProjectShare.project_id == pid,
                                              ProjectShare.customer_org_id == ctx.org_id,
                                              ProjectShare.revoked_at.is_(None)))
    if sh is None:
        raise not_found("Projektia")
    stmt = select(Project).where(Project.id == pid, Project.organization_id == sh.owner_org_id)
    if lock:
        stmt = stmt.with_for_update().execution_options(populate_existing=True)
    project = db.scalar(stmt)
    if project is None:
        raise not_found("Projektia")
    if need == "write" and ctx.role not in WRITE_ROLES:
        raise forbidden("Katselijan rooli ei voi lähettää kommentteja tai tarjouspyyntöjä.")
    if need == "decide" and ctx.role not in DECIDE_ROLES:
        raise forbidden("Tarjouksen hyväksyntä tai hylkäys vaatii asiakkaan tai organisaation omistajan roolin.")
    owner_org = db.get(Organization, sh.owner_org_id)
    return PortalAccess(project, sh, owner_org, Ctx(user=ctx.user, org=owner_org, role="customer"))


def visible_quotation_filter():
    """Asiakas näkee tarjouksen vasta, kun se on lähetetty (sent_at). Luonnos ja tarkastettu pysyvät sisäisinä."""
    return Quotation.sent_at.is_not(None)


def list_portal_projects(db: Session, ctx: Ctx, limit: int, offset: int) -> tuple[list[dict[str, Any]], int]:
    base = (ProjectShare.customer_org_id == ctx.org_id, ProjectShare.revoked_at.is_(None))
    total = db.scalar(select(func.count()).select_from(ProjectShare).where(*base)) or 0
    nq = (select(func.count()).select_from(Quotation).where(Quotation.project_id == Project.id,
                                                          Quotation.customer_org_id == ctx.org_id,
                                                          visible_quotation_filter()).correlate(Project)
          .scalar_subquery())
    rows = db.execute(
        select(Project, ProjectVersion.status, ProjectShare.created_at, Organization.name, nq)
        .join(ProjectShare, ProjectShare.project_id == Project.id)
        .join(ProjectVersion, (ProjectVersion.project_id == Project.id) & (ProjectVersion.version == Project.current_version))
        .join(Organization, Organization.id == Project.organization_id)
        .where(*base).order_by(ProjectShare.created_at.desc(), Project.id).limit(limit).offset(offset)).all()
    out = [{"id": str(p.id), "name": p.name, "status": st, "current_version": p.current_version,
            "owner_organization": on, "shared_at": _iso(sc), "updated_at": _iso(p.updated_at),
            "quotations_count": int(n or 0)} for p, st, sc, on, n in rows]
    return out, total


# ------------------------------------------------------------------ kommentit

MAX_COMMENTS_PER_PROJECT = 1000      # henkilökunnan kommentit per ketju (projekti + asiakasorganisaatio)


def add_comment(db: Session, project: Project, author: Ctx, kind: str, body: str,
                customer_org_id: Optional[uuid.UUID]) -> ProjectComment:
    """Ketju = projekti + asiakasorganisaatio (BUG-023). Kiintiöt erikseen asiakkaille ja henkilökunnalle sekä
    nopeusrajat per käyttäjä ja per ketju (BUG-027)."""
    from ..ratelimit import check_comment_rate
    cond = [ProjectComment.project_id == project.id, ProjectComment.author_kind == kind,
            ProjectComment.customer_org_id.is_(None) if customer_org_id is None
            else ProjectComment.customer_org_id == customer_org_id]
    n = db.scalar(select(func.count()).select_from(ProjectComment).where(*cond)) or 0
    cap = get_settings().MAX_CUSTOMER_COMMENTS_PER_THREAD if kind == "customer" else MAX_COMMENTS_PER_PROJECT
    if n >= cap:
        raise ApiError(409, "LIMIT", f"Ketjussa voi olla enintään {cap} {'asiakkaan' if kind == 'customer' else 'henkilökunnan'} kommenttia.")
    check_comment_rate(str(author.user_id), f"{project.id}:{customer_org_id}")
    c = ProjectComment(project_id=project.id, organization_id=project.organization_id, author_user_id=author.user_id,
                       author_org_id=author.org_id, author_kind=kind, body=body, customer_org_id=customer_org_id)
    db.add(c)
    db.flush()
    audit(db, Ctx(user=author.user, org=db.get(Organization, project.organization_id), role=author.role),
          "comment.create", "project", str(project.id), {"comment_id": str(c.id), "author_kind": kind,
                                                        "actor_org_id": str(author.org_id),
                                                        "customer_org_id": str(customer_org_id) if customer_org_id else None})
    return c


def list_comments(db: Session, project: Project, limit: int, offset: int, *,
                  customer_org_id: Optional[uuid.UUID] = None) -> tuple[list[dict[str, Any]], int]:
    """customer_org_id annettu → vain kyseisen asiakasorganisaation ketju (portaali antaa aina oman organisaationsa);
    None → kaikki ketjut (vain henkilökunnan reitti)."""
    cond = [ProjectComment.project_id == project.id]
    if customer_org_id is not None:
        cond.append(ProjectComment.customer_org_id == customer_org_id)
    total = db.scalar(select(func.count()).select_from(ProjectComment).where(*cond)) or 0
    rows = db.execute(select(ProjectComment, User.display_name, Organization.name)
                      .outerjoin(User, User.id == ProjectComment.author_user_id)
                      .outerjoin(Organization, Organization.id == ProjectComment.author_org_id)
                      .where(*cond)
                      .order_by(ProjectComment.created_at, ProjectComment.id).limit(limit).offset(offset)).all()
    return [comment_json(c, un, on) for c, un, on in rows], total


def comment_json(c: ProjectComment, user_name: Optional[str], org_name: Optional[str]) -> dict[str, Any]:
    return {"id": str(c.id), "project_id": str(c.project_id), "author_kind": c.author_kind,
            "customer_org_id": str(c.customer_org_id) if c.customer_org_id else None,
            "author_name": user_name, "author_organization": org_name, "body": c.body, "created_at": _iso(c.created_at)}
