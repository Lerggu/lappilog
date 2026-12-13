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

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..auth import Ctx, hash_password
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


# ------------------------------------------------------------------ kutsut

def invitation_status(inv: PortalInvitation) -> str:
    if inv.accepted_at is not None:
        return "accepted"
    if inv.revoked_at is not None:
        return "revoked"
    if inv.expires_at <= _now():
        return "expired"
    return "pending"


def invitation_json(inv: PortalInvitation, *, token: Optional[str] = None) -> dict[str, Any]:
    out = {"id": str(inv.id), "purpose": inv.purpose, "kind": inv.kind, "email": inv.email, "name": inv.name,
           "organization_name": inv.organization_name,
           "project_id": str(inv.project_id) if inv.project_id else None,
           "customer_id": str(inv.customer_id) if inv.customer_id else None,
           "target_org_id": str(inv.target_org_id) if inv.target_org_id else None,
           "commission_pct": pct_str(inv.commission_pct) if inv.commission_pct is not None else None,
           "status": invitation_status(inv), "expires_at": _iso(inv.expires_at), "created_at": _iso(inv.created_at),
           "accepted_at": _iso(inv.accepted_at), "created_org_id": str(inv.created_org_id) if inv.created_org_id else None}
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
            PortalInvitation.accepted_at.is_(None), PortalInvitation.revoked_at.is_(None)).with_for_update()):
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
                                                   PortalInvitation.organization_id == ctx.org_id).with_for_update())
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
        stmt = stmt.with_for_update()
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


def accept_invitation(db: Session, token: str, password: str, display_name: Optional[str]) -> tuple[User, Organization, str]:
    """Kertakäyttöinen: rivi lukitaan, tila tarkistetaan ja accepted_at asetetaan samassa transaktiossa."""
    if len(password) < MIN_PASSWORD:
        raise ApiError(422, "VALIDATION_ERROR", f"Salasanan vähimmäispituus on {MIN_PASSWORD} merkkiä.")
    inv = _load_invitation(db, token, lock=True)
    inviter = db.get(Organization, inv.organization_id)
    if inviter is None:
        raise ApiError(404, "INVITATION_NOT_FOUND", "Kutsu ei kelpaa.")
    if db.scalar(select(User.id).where(User.email == inv.email)) is not None:
        raise ApiError(409, "EMAIL_IN_USE", "Sähköpostiosoitteella on jo tili. Kutsua ei voi hyväksyä olemassa olevalle "
                                            "tilille; ota yhteys kutsujaan.")
    name = (display_name or inv.name or inv.email.split("@")[0]).strip()[:200] or "Käyttäjä"
    user = User(email=inv.email, password_hash=hash_password(password), display_name=name)
    db.add(user)
    db.flush()
    if inv.target_org_id is not None:
        org = db.get(Organization, inv.target_org_id)
        if org is None or org.kind != "customer":
            raise ApiError(410, "INVITATION_REVOKED", "Kutsun kohdeorganisaatio ei ole enää käytettävissä.")
    else:
        org = Organization(name=(inv.organization_name or name)[:200],
                           kind="reseller" if inv.purpose == "reseller" else "customer")
        db.add(org)
        db.flush()
    role = "owner" if inv.purpose == "reseller" else "customer"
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
           "project_id": str(inv.project_id) if inv.project_id else None})
    return user, org, role


# ------------------------------------------------------------------ jaot

def _upsert_share(db: Session, project: Project, customer_org_id: uuid.UUID, by: Optional[uuid.UUID]) -> tuple[ProjectShare, bool]:
    sh = db.scalar(select(ProjectShare).where(ProjectShare.project_id == project.id,
                                              ProjectShare.customer_org_id == customer_org_id).with_for_update())
    if sh is None:
        sh = ProjectShare(project_id=project.id, owner_org_id=project.organization_id,
                          customer_org_id=customer_org_id, role="customer", shared_by=by)
        db.add(sh)
        db.flush()
        return sh, True
    created = sh.revoked_at is not None
    if created:
        sh.revoked_at, sh.shared_by, sh.created_at = None, by, _now()
    return sh, created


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
                                              ProjectShare.owner_org_id == ctx.org_id).with_for_update())
    if sh is None or sh.revoked_at is not None:
        raise not_found("Jakoa")
    sh.revoked_at = _now()
    audit(db, ctx, "share.revoke", "project", str(project.id), {"customer_org_id": str(sh.customer_org_id),
                                                               "share_id": str(sh.id)})
    return sh


def share_json(sh: ProjectShare, names: dict[uuid.UUID, str]) -> dict[str, Any]:
    return {"id": str(sh.id), "project_id": str(sh.project_id), "customer_org_id": str(sh.customer_org_id),
            "customer_organization": names.get(sh.customer_org_id), "role": sh.role,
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
        stmt = stmt.with_for_update()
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

MAX_COMMENTS_PER_PROJECT = 1000


def add_comment(db: Session, project: Project, author: Ctx, kind: str, body: str) -> ProjectComment:
    n = db.scalar(select(func.count()).select_from(ProjectComment).where(ProjectComment.project_id == project.id)) or 0
    if n >= MAX_COMMENTS_PER_PROJECT:
        raise ApiError(409, "LIMIT", f"Projektilla voi olla enintään {MAX_COMMENTS_PER_PROJECT} kommenttia.")
    c = ProjectComment(project_id=project.id, organization_id=project.organization_id, author_user_id=author.user_id,
                       author_org_id=author.org_id, author_kind=kind, body=body)
    db.add(c)
    db.flush()
    audit(db, Ctx(user=author.user, org=db.get(Organization, project.organization_id), role=author.role),
          "comment.create", "project", str(project.id), {"comment_id": str(c.id), "author_kind": kind,
                                                        "actor_org_id": str(author.org_id)})
    return c


def list_comments(db: Session, project: Project, limit: int, offset: int) -> tuple[list[dict[str, Any]], int]:
    total = db.scalar(select(func.count()).select_from(ProjectComment).where(ProjectComment.project_id == project.id)) or 0
    rows = db.execute(select(ProjectComment, User.display_name, Organization.name)
                      .outerjoin(User, User.id == ProjectComment.author_user_id)
                      .outerjoin(Organization, Organization.id == ProjectComment.author_org_id)
                      .where(ProjectComment.project_id == project.id)
                      .order_by(ProjectComment.created_at, ProjectComment.id).limit(limit).offset(offset)).all()
    return [comment_json(c, un, on) for c, un, on in rows], total


def comment_json(c: ProjectComment, user_name: Optional[str], org_name: Optional[str]) -> dict[str, Any]:
    return {"id": str(c.id), "project_id": str(c.project_id), "author_kind": c.author_kind,
            "author_name": user_name, "author_organization": org_name, "body": c.body, "created_at": _iso(c.created_at)}
