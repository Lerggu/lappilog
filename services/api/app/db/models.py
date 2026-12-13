"""SQLAlchemy 2 -mallit (MVP-osajoukko CLAUDE.md §13:sta; ks. docs/DATABASE.md).

Moniasiakkuus: jokaisella liiketoimintarivillä on organization_id (suoraan tai projektin kautta), ja
jokainen kysely suodatetaan kutsujan organisaatiolla (app/services/access.py).
"""
from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Any, Optional

from sqlalchemy import (BigInteger, Boolean, CheckConstraint, Date, DateTime, ForeignKey, Identity, Index, Integer,
                        LargeBinary, Numeric, String, Text, UniqueConstraint, func, text)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

ROLES = ("owner", "designer", "viewer", "customer", "production")


class Base(DeclarativeBase):
    pass


def _pk() -> Mapped[uuid.UUID]:
    return mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)


def _created() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


def _org_fk() -> Mapped[uuid.UUID]:
    return mapped_column(UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False,
                         index=True)


def _user_fk(nullable: bool = True) -> Mapped[Optional[uuid.UUID]]:
    return mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=nullable)


class Organization(Base):
    __tablename__ = "organizations"
    __table_args__ = (CheckConstraint("kind in ('manufacturer','customer','reseller')", name="ck_organizations_kind"),
                      CheckConstraint("language in ('fi','sv','en','de')", name="ck_organizations_language"),
                      CheckConstraint("country ~ '^[A-Z]{2}$'", name="ck_organizations_country"),
                      CheckConstraint("display_currency is null or display_currency in ('EUR','SEK','NOK')",
                                      name="ck_organizations_display_currency"),
                      CheckConstraint("slug is null or slug ~ '^[a-z0-9][a-z0-9-]{1,61}[a-z0-9]$'",
                                      name="ck_organizations_slug"),
                      Index("uq_organizations_slug", "slug", unique=True, postgresql_where=text("slug is not null")),
                      # SEC-042: uniikkius vain vahvistetuille verkkotunnuksille; vahvistamaton väite ei varaa tunnusta
                      Index("uq_organizations_custom_domain", "custom_domain", unique=True,
                            postgresql_where=text("custom_domain is not null and custom_domain_verified")),
                      Index("ix_organizations_custom_domain", "custom_domain",
                            postgresql_where=text("custom_domain is not null")))
    id: Mapped[uuid.UUID] = _pk()
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    # manufacturer = valmistaja/myyjä (sisäinen AI-kanava owner/designer-rooleille), customer = asiakasorganisaatio
    kind: Mapped[str] = mapped_column(String(20), nullable=False, default="customer", server_default="customer")
    # vaihe 3: valmistaja ottaa vastaan tarjouspyyntöjä kuluttajilta (reseller-sopimus ohittaa tämän)
    accepts_quote_requests: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False,
                                                         server_default="false")
    # vaihe 5: kieli (fi/sv/en/de), sijaintimaa (ISO 3166-1 alpha-2; maaprofiili), näyttövaluutta (null = maan valuutta),
    # julkinen tunnus (slug) ja oma verkkotunnus (ei DNS-automaatiota; haku verkkotunnuksella vain kun domain_verified)
    language: Mapped[str] = mapped_column(String(5), nullable=False, default="fi", server_default="fi")
    country: Mapped[str] = mapped_column(String(2), nullable=False, default="FI", server_default="FI")
    display_currency: Mapped[Optional[str]] = mapped_column(String(3))
    slug: Mapped[Optional[str]] = mapped_column(String(63))
    custom_domain: Mapped[Optional[str]] = mapped_column(String(253))
    custom_domain_verified: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")
    # SEC-042: DNS TXT -vahvistuksen satunnainen tunniste (arvo `<prefix>=<token>`); luodaan verkkotunnusta asetettaessa
    custom_domain_token: Mapped[Optional[str]] = mapped_column(String(64))
    custom_domain_claimed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = _created()


class SlugReservation(Base):
    """SEC-043: vapautunut slug on varattu entiselle omistajalle karenssin ajan (upotusosoitteen kaappauksen esto)."""
    __tablename__ = "slug_reservations"
    slug: Mapped[str] = mapped_column(String(63), primary_key=True)
    organization_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"),
                                                       nullable=False, index=True)
    reserved_until: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_at: Mapped[datetime] = _created()


class User(Base):
    __tablename__ = "users"
    __table_args__ = (CheckConstraint("language is null or language in ('fi','sv','en','de')", name="ck_users_language"),)
    id: Mapped[uuid.UUID] = _pk()
    email: Mapped[str] = mapped_column(String(320), nullable=False, unique=True)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    display_name: Mapped[Optional[str]] = mapped_column(String(200))
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default="true")
    # SEC-035: kutsulla luodun tilin sähköpostia ei ole varmennettu (kutsuja valitsee salasanan); muut true
    email_verified: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default="true")
    language: Mapped[Optional[str]] = mapped_column(String(5))      # vaihe 5: null = automaattinen (Accept-Language)
    created_at: Mapped[datetime] = _created()


class Membership(Base):
    __tablename__ = "memberships"
    __table_args__ = (UniqueConstraint("user_id", "organization_id"),
                      CheckConstraint("role in ('owner','designer','viewer','customer','production')",
                                      name="ck_memberships_role"))
    id: Mapped[uuid.UUID] = _pk()
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"),
                                               nullable=False, index=True)
    organization_id: Mapped[uuid.UUID] = _org_fk()
    role: Mapped[str] = mapped_column(String(20), nullable=False)
    created_at: Mapped[datetime] = _created()


class Customer(Base):
    __tablename__ = "customers"
    id: Mapped[uuid.UUID] = _pk()
    organization_id: Mapped[uuid.UUID] = _org_fk()
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    email: Mapped[Optional[str]] = mapped_column(String(320))
    phone: Mapped[Optional[str]] = mapped_column(String(50))
    address: Mapped[Optional[dict[str, Any]]] = mapped_column(JSONB)
    created_at: Mapped[datetime] = _created()


class Project(Base):
    __tablename__ = "projects"
    __table_args__ = (CheckConstraint("country is null or country ~ '^[A-Z]{2}$'", name="ck_projects_country"),
                      CheckConstraint("source in ('app','embed')", name="ck_projects_source"))
    id: Mapped[uuid.UUID] = _pk()
    organization_id: Mapped[uuid.UUID] = _org_fk()
    customer_id: Mapped[Optional[uuid.UUID]] = mapped_column(UUID(as_uuid=True),
                                                             ForeignKey("customers.id", ondelete="SET NULL"))
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    manufacturer: Mapped[str] = mapped_column(String(50), nullable=False, default="vaara", server_default="vaara")
    current_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    created_by: Mapped[Optional[uuid.UUID]] = _user_fk()
    # vaihe 5: tontin sijaintimaa (null = organisaation maa) ja alkuperä (app | embed = upotetun suunnittelijan luonnos)
    country: Mapped[Optional[str]] = mapped_column(String(2))
    source: Mapped[str] = mapped_column(String(10), nullable=False, default="app", server_default="app")
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(),
                                                 onupdate=func.now(), nullable=False)


class ToolEvent(Base):
    """Tapahtumaloki: jokainen työkalukutsu (UI tai AI), luonti, undo ja redo."""
    __tablename__ = "tool_events"
    __table_args__ = (Index("ix_tool_events_project_seq", "project_id", "seq"),
                      CheckConstraint("kind in ('create','mutate','compute','undo','redo')", name="ck_tool_events_kind"))
    id: Mapped[uuid.UUID] = _pk()
    seq: Mapped[int] = mapped_column(BigInteger, Identity(always=True), nullable=False, unique=True)
    project_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"),
                                                  nullable=False)
    organization_id: Mapped[uuid.UUID] = _org_fk()
    user_id: Mapped[Optional[uuid.UUID]] = _user_fk()
    tool: Mapped[str] = mapped_column(String(64), nullable=False)
    kind: Mapped[str] = mapped_column(String(16), nullable=False)
    source: Mapped[str] = mapped_column(String(16), nullable=False, default="ui")      # ui | ai | system
    args: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    result_summary: Mapped[Optional[str]] = mapped_column(Text)
    changed_paths: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    version_before: Mapped[Optional[int]] = mapped_column(Integer)
    version_after: Mapped[Optional[int]] = mapped_column(Integer)
    target_event_id: Mapped[Optional[uuid.UUID]] = mapped_column(UUID(as_uuid=True))   # undo/redo kohde
    undone: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")
    redoable: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")
    created_at: Mapped[datetime] = _created()


class ProjectVersion(Base):
    __tablename__ = "project_versions"
    __table_args__ = (UniqueConstraint("project_id", "version"),)
    id: Mapped[uuid.UUID] = _pk()
    project_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"),
                                                  nullable=False, index=True)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    spec: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    spec_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(40), nullable=False)
    event_id: Mapped[Optional[uuid.UUID]] = mapped_column(UUID(as_uuid=True),
                                                         ForeignKey("tool_events.id", ondelete="SET NULL"))
    created_by: Mapped[Optional[uuid.UUID]] = _user_fk()
    created_at: Mapped[datetime] = _created()


class AIConversation(Base):
    __tablename__ = "ai_conversations"
    __table_args__ = (UniqueConstraint("project_id", "user_id"),)
    id: Mapped[uuid.UUID] = _pk()
    organization_id: Mapped[uuid.UUID] = _org_fk()
    project_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"),
                                                  nullable=False)
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"),
                                               nullable=False)
    messages: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, nullable=False, default=list)
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(),
                                                 onupdate=func.now(), nullable=False)


class AuditLog(Base):
    __tablename__ = "audit_logs"
    __table_args__ = (Index("ix_audit_logs_org_created", "organization_id", "created_at"),)
    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    organization_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"))
    user_id: Mapped[Optional[uuid.UUID]] = _user_fk()
    action: Mapped[str] = mapped_column(String(100), nullable=False)
    entity_type: Mapped[Optional[str]] = mapped_column(String(50))
    entity_id: Mapped[Optional[str]] = mapped_column(String(100))
    data: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    created_at: Mapped[datetime] = _created()


class Document(Base):
    """Viennin metatiedot (sisältö muodostetaan aina uudelleen speksistä)."""
    __tablename__ = "documents"
    id: Mapped[uuid.UUID] = _pk()
    organization_id: Mapped[uuid.UUID] = _org_fk()
    project_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"),
                                                  nullable=False, index=True)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    kind: Mapped[str] = mapped_column(String(50), nullable=False)
    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    content_type: Mapped[str] = mapped_column(String(100), nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    created_by: Mapped[Optional[uuid.UUID]] = _user_fk()
    created_at: Mapped[datetime] = _created()


class PriceList(Base):
    __tablename__ = "price_lists"
    id: Mapped[uuid.UUID] = _pk()
    organization_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), index=True)   # NULL = yleinen
    manufacturer: Mapped[str] = mapped_column(String(50), nullable=False)
    version: Mapped[str] = mapped_column(String(50), nullable=False)
    data: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    is_example: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default="true")
    created_at: Mapped[datetime] = _created()


QUOTATION_STATUSES = ("draft", "reviewed", "sent", "accepted", "rejected", "expired", "stale", "superseded")


class Quotation(Base):
    """Tarjous (vaihe 2). Sidottu ProjectVersioniin (version + spec_hash); mallin muutos → stale.
    Rivit ja summat ovat data-JSONB:ssä kokonaislukusentteinä; sarakkeet ovat haku- ja tilakoneen käyttöön."""
    __tablename__ = "quotations"
    __table_args__ = (UniqueConstraint("organization_id", "number"),
                      CheckConstraint("status in ('draft','reviewed','sent','accepted','rejected','expired','stale',"
                                      "'superseded')", name="ck_quotations_status"))
    id: Mapped[uuid.UUID] = _pk()
    organization_id: Mapped[uuid.UUID] = _org_fk()
    project_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"),
                                                  nullable=False, index=True)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    spec_hash: Mapped[Optional[str]] = mapped_column(String(64))
    number: Mapped[str] = mapped_column(String(40), nullable=False)
    revision: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default="1")
    supersedes_id: Mapped[Optional[uuid.UUID]] = mapped_column(UUID(as_uuid=True),
                                                               ForeignKey("quotations.id", ondelete="SET NULL"))
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="draft", server_default="draft")
    data: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    total_excl_vat_eur: Mapped[float] = mapped_column(Numeric(14, 2), nullable=False)
    total_incl_vat_eur: Mapped[float] = mapped_column(Numeric(14, 2), nullable=False)
    contains_example_prices: Mapped[bool] = mapped_column(Boolean, nullable=False)
    valid_until: Mapped[Optional[date]] = mapped_column(Date)
    created_by: Mapped[Optional[uuid.UUID]] = _user_fk()
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    reviewed_by: Mapped[Optional[uuid.UUID]] = _user_fk()
    reviewed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    sent_by: Mapped[Optional[uuid.UUID]] = _user_fk()
    sent_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    decided_by: Mapped[Optional[uuid.UUID]] = _user_fk()     # hyväksyjä/hylkääjä
    decided_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    decision_note: Mapped[Optional[str]] = mapped_column(Text)
    decided_via: Mapped[Optional[str]] = mapped_column(String(20))   # vaihe 3: staff | customer | reseller
    # BUG-023: asiakasorganisaatio, jolle tarjous on osoitettu (portaali rajaa tähän)
    customer_org_id: Mapped[Optional[uuid.UUID]] = mapped_column(UUID(as_uuid=True),
                                                                 ForeignKey("organizations.id", ondelete="SET NULL"),
                                                                 index=True)


class PurchaseOrder(Base):
    """Tilausluonnos valmistajalle. Ei koskaan lähetetä automaattisesti (CLAUDE.md §7, §22)."""
    __tablename__ = "purchase_orders"
    __table_args__ = (UniqueConstraint("organization_id", "number"),
                      CheckConstraint("status in ('draft','stale','approved','sent')", name="ck_purchase_orders_status"))
    id: Mapped[uuid.UUID] = _pk()
    organization_id: Mapped[uuid.UUID] = _org_fk()
    project_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"),
                                                  nullable=False, index=True)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    number: Mapped[str] = mapped_column(String(40), nullable=False)
    supplier: Mapped[str] = mapped_column(String(100), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="draft", server_default="draft")
    data: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    total_volume_m3: Mapped[float] = mapped_column(Numeric(12, 4), nullable=False)
    created_by: Mapped[Optional[uuid.UUID]] = _user_fk()
    created_at: Mapped[datetime] = _created()
    approved_by: Mapped[Optional[uuid.UUID]] = _user_fk()
    approved_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    sent_by: Mapped[Optional[uuid.UUID]] = _user_fk()          # vaihe 3: pelkkä tilamerkintä, ei lähetystä
    sent_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))


# ------------------------------------------------------------------ vaihe 3: portaali, tilaukset, jälleenmyyjät

class PortalInvitation(Base):
    """Kertakäyttöinen, vanheneva kutsu. Kantaan tallennetaan vain tokenin SHA-256-tiiviste."""
    __tablename__ = "portal_invitations"
    __table_args__ = (Index("ix_portal_invitations_org_created", "organization_id", "created_at"),
                      CheckConstraint("purpose in ('customer','reseller','production')",
                                      name="ck_portal_invitations_purpose"),
                      CheckConstraint("kind in ('individual','organization')", name="ck_portal_invitations_kind"))
    id: Mapped[uuid.UUID] = _pk()
    organization_id: Mapped[uuid.UUID] = _org_fk()                      # kutsuja (valmistaja tai jälleenmyyjä)
    invited_by: Mapped[Optional[uuid.UUID]] = _user_fk()
    purpose: Mapped[str] = mapped_column(String(20), nullable=False)
    kind: Mapped[str] = mapped_column(String(20), nullable=False)
    email: Mapped[str] = mapped_column(String(320), nullable=False)
    name: Mapped[Optional[str]] = mapped_column(String(200))
    organization_name: Mapped[Optional[str]] = mapped_column(String(200))
    project_id: Mapped[Optional[uuid.UUID]] = mapped_column(UUID(as_uuid=True),
                                                            ForeignKey("projects.id", ondelete="CASCADE"))
    customer_id: Mapped[Optional[uuid.UUID]] = mapped_column(UUID(as_uuid=True),
                                                             ForeignKey("customers.id", ondelete="SET NULL"))
    target_org_id: Mapped[Optional[uuid.UUID]] = mapped_column(UUID(as_uuid=True),
                                                               ForeignKey("organizations.id", ondelete="SET NULL"))
    commission_pct: Mapped[Optional[Any]] = mapped_column(Numeric(5, 2))
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    accepted_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    accepted_user_id: Mapped[Optional[uuid.UUID]] = _user_fk()
    created_org_id: Mapped[Optional[uuid.UUID]] = mapped_column(UUID(as_uuid=True),
                                                                ForeignKey("organizations.id", ondelete="SET NULL"))
    revoked_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = _created()


class ProjectShare(Base):
    """Projektin jako asiakasorganisaatiolle (rooli customer: asiakasversiot, kommentit, tarjouspyyntö, päätös)."""
    __tablename__ = "project_shares"
    __table_args__ = (UniqueConstraint("project_id", "customer_org_id"),
                      CheckConstraint("role in ('customer')", name="ck_project_shares_role"))
    id: Mapped[uuid.UUID] = _pk()
    project_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"),
                                                  nullable=False, index=True)
    owner_org_id: Mapped[uuid.UUID] = _org_fk()
    customer_org_id: Mapped[uuid.UUID] = _org_fk()
    role: Mapped[str] = mapped_column(String(20), nullable=False, default="customer", server_default="customer")
    shared_by: Mapped[Optional[uuid.UUID]] = _user_fk()
    created_at: Mapped[datetime] = _created()
    revoked_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))


class QuoteRequest(Base):
    """Tarjouspyyntö valmistajan jonoon (organization_id = valmistaja)."""
    __tablename__ = "quote_requests"
    __table_args__ = (UniqueConstraint("organization_id", "number"),
                      Index("ix_quote_requests_queue", "organization_id", "status", "created_at"),
                      Index("ix_quote_requests_quotation_id", "quotation_id"),
                      # BUG-025: yksi avoin pyyntö per pyytäjä + valmistaja + lähdeprojekti
                      Index("uq_quote_requests_open", "requester_org_id", "organization_id", "source_project_id",
                            unique=True, postgresql_where=text("status <> 'closed' and source_project_id is not null")),
                      CheckConstraint("status in ('new','in_progress','quoted','closed')",
                                      name="ck_quote_requests_status"))
    id: Mapped[uuid.UUID] = _pk()
    organization_id: Mapped[uuid.UUID] = _org_fk()
    number: Mapped[str] = mapped_column(String(40), nullable=False)
    project_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"),
                                                  nullable=False, index=True)
    source_project_id: Mapped[Optional[uuid.UUID]] = mapped_column(UUID(as_uuid=True),
                                                                   ForeignKey("projects.id", ondelete="SET NULL"))
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    spec_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    requester_org_id: Mapped[uuid.UUID] = _org_fk()
    requester_user_id: Mapped[Optional[uuid.UUID]] = _user_fk()
    reseller_org_id: Mapped[Optional[uuid.UUID]] = mapped_column(UUID(as_uuid=True),
                                                                 ForeignKey("organizations.id", ondelete="SET NULL"))
    customer_id: Mapped[Optional[uuid.UUID]] = mapped_column(UUID(as_uuid=True),
                                                             ForeignKey("customers.id", ondelete="SET NULL"))
    customer_name: Mapped[Optional[str]] = mapped_column(String(200))
    message: Mapped[Optional[str]] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="new", server_default="new")
    assigned_to: Mapped[Optional[uuid.UUID]] = _user_fk()
    quotation_id: Mapped[Optional[uuid.UUID]] = mapped_column(UUID(as_uuid=True),
                                                              ForeignKey("quotations.id", ondelete="SET NULL"))
    closed_reason: Mapped[Optional[str]] = mapped_column(String(30))
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    closed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))


class ProjectComment(Base):
    __tablename__ = "project_comments"
    __table_args__ = (Index("ix_project_comments_project_created", "project_id", "created_at"),
                      Index("ix_project_comments_thread", "project_id", "customer_org_id", "created_at"),
                      CheckConstraint("author_kind in ('staff','customer')", name="ck_project_comments_kind"))
    id: Mapped[uuid.UUID] = _pk()
    project_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"),
                                                  nullable=False)
    organization_id: Mapped[uuid.UUID] = _org_fk()                      # projektin omistaja
    author_user_id: Mapped[Optional[uuid.UUID]] = _user_fk()
    author_org_id: Mapped[Optional[uuid.UUID]] = mapped_column(UUID(as_uuid=True),
                                                               ForeignKey("organizations.id", ondelete="SET NULL"))
    author_kind: Mapped[str] = mapped_column(String(10), nullable=False)
    # BUG-023: ketju per asiakasorganisaatio (asiakkaan kommentti = oma org; henkilökunnan = vastaanottaja)
    customer_org_id: Mapped[Optional[uuid.UUID]] = mapped_column(UUID(as_uuid=True),
                                                                 ForeignKey("organizations.id", ondelete="SET NULL"))
    body: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = _created()


ORDER_STATUSES = ("draft", "confirmed", "in_production", "delivered", "completed", "cancelled")


class Order(Base):
    """Tilaus hyväksytystä tarjouksesta (valmistajan organisaatiossa). Vain asiakashinta senteissä – ei kustannuksia."""
    __tablename__ = "orders"
    __table_args__ = (UniqueConstraint("organization_id", "number"),
                      Index("uq_orders_quotation_active", "quotation_id", unique=True,
                            postgresql_where=text("status <> 'cancelled'")),
                      Index("ix_orders_org_status_created", "organization_id", "status", "created_at"),
                      Index("ix_orders_reseller", "reseller_org_id", "created_at"),
                      Index("ix_orders_customer_org", "customer_org_id", "created_at"),
                      CheckConstraint("status in ('draft','confirmed','in_production','delivered','completed',"
                                      "'cancelled')", name="ck_orders_status"))
    id: Mapped[uuid.UUID] = _pk()
    organization_id: Mapped[uuid.UUID] = _org_fk()
    number: Mapped[str] = mapped_column(String(40), nullable=False)
    project_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("projects.id", ondelete="RESTRICT"),
                                                  nullable=False, index=True)
    quotation_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True),
                                                    ForeignKey("quotations.id", ondelete="RESTRICT"), nullable=False)
    quote_request_id: Mapped[Optional[uuid.UUID]] = mapped_column(UUID(as_uuid=True),
                                                                  ForeignKey("quote_requests.id", ondelete="SET NULL"))
    reseller_org_id: Mapped[Optional[uuid.UUID]] = mapped_column(UUID(as_uuid=True),
                                                                 ForeignKey("organizations.id", ondelete="SET NULL"))
    # BUG-023: asiakasorganisaatio, jonka tilaus on (asiakas näkee vain omansa)
    customer_org_id: Mapped[Optional[uuid.UUID]] = mapped_column(UUID(as_uuid=True),
                                                                 ForeignKey("organizations.id", ondelete="SET NULL"))
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    spec_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="draft", server_default="draft")
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="EUR", server_default="EUR")
    net_cents: Mapped[int] = mapped_column(BigInteger, nullable=False)
    vat_cents: Mapped[int] = mapped_column(BigInteger, nullable=False)
    gross_cents: Mapped[int] = mapped_column(BigInteger, nullable=False)
    contains_example_prices: Mapped[bool] = mapped_column(Boolean, nullable=False)
    customer_name: Mapped[Optional[str]] = mapped_column(String(200))
    delivery_address: Mapped[Optional[dict[str, Any]]] = mapped_column(JSONB)
    customer_notes: Mapped[Optional[str]] = mapped_column(Text)      # BUG-024: näkyy asiakkaalle
    internal_notes: Mapped[Optional[str]] = mapped_column(Text)      # BUG-024: vain valmistajan sisäinen näkymä
    commission_pct: Mapped[Optional[Any]] = mapped_column(Numeric(5, 2))
    commission_cents: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0, server_default="0")
    purchase_order_id: Mapped[Optional[uuid.UUID]] = mapped_column(UUID(as_uuid=True),
                                                                   ForeignKey("purchase_orders.id", ondelete="SET NULL"))
    created_by: Mapped[Optional[uuid.UUID]] = _user_fk()
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    confirmed_by: Mapped[Optional[uuid.UUID]] = _user_fk()
    confirmed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    cancel_reason: Mapped[Optional[str]] = mapped_column(Text)


class Shipment(Base):
    __tablename__ = "shipments"
    __table_args__ = (CheckConstraint("status in ('planned','dispatched','delivered','cancelled')",
                                      name="ck_shipments_status"),)
    id: Mapped[uuid.UUID] = _pk()
    order_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("orders.id", ondelete="CASCADE"),
                                                nullable=False, index=True)
    organization_id: Mapped[uuid.UUID] = _org_fk()
    planned_date: Mapped[Optional[date]] = mapped_column(Date)
    delivery_address: Mapped[Optional[dict[str, Any]]] = mapped_column(JSONB)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="planned", server_default="planned")
    tracking_note: Mapped[Optional[str]] = mapped_column(Text)
    dispatched_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    delivered_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    created_by: Mapped[Optional[uuid.UUID]] = _user_fk()
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))


class OrderEvent(Base):
    """Tilauksen ja toimitusten tapahtumahistoria (asiakkaalle näkyvä; huomautus näkyy asiakkaalle)."""
    __tablename__ = "order_events"
    __table_args__ = (Index("ix_order_events_order_created", "order_id", "created_at"),
                      CheckConstraint("kind in ('order','shipment')", name="ck_order_events_kind"))
    id: Mapped[uuid.UUID] = _pk()
    order_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("orders.id", ondelete="CASCADE"),
                                                nullable=False)
    shipment_id: Mapped[Optional[uuid.UUID]] = mapped_column(UUID(as_uuid=True),
                                                             ForeignKey("shipments.id", ondelete="CASCADE"))
    kind: Mapped[str] = mapped_column(String(10), nullable=False)
    from_status: Mapped[Optional[str]] = mapped_column(String(20))
    to_status: Mapped[str] = mapped_column(String(20), nullable=False)
    note: Mapped[Optional[str]] = mapped_column(Text)
    user_id: Mapped[Optional[uuid.UUID]] = _user_fk()
    created_at: Mapped[datetime] = _created()


class ResellerAgreement(Base):
    """Valmistajan ja jälleenmyyjän sopimus: provisio-% (konfiguroitava, BR avoin: malli) ja aktiivisuus."""
    __tablename__ = "reseller_agreements"
    __table_args__ = (UniqueConstraint("manufacturer_org_id", "reseller_org_id"),
                      CheckConstraint("commission_pct >= 0 and commission_pct <= 100",
                                      name="ck_reseller_agreements_pct"))
    id: Mapped[uuid.UUID] = _pk()
    manufacturer_org_id: Mapped[uuid.UUID] = _org_fk()
    reseller_org_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True),
                                                       ForeignKey("organizations.id", ondelete="CASCADE"),
                                                       nullable=False, index=True)
    commission_pct: Mapped[Any] = mapped_column(Numeric(5, 2), nullable=False)
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default="true")
    created_by: Mapped[Optional[uuid.UUID]] = _user_fk()
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))


# ------------------------------------------------------------------ vaihe 4: teollinen valmistus (docs/PRODUCTION.md)

class MachineProfile(Base):
    """Yleinen koneprofiili (ei konekohtaista adapteria). status = unverified, kunnes ihminen vahvistaa rajat lähteineen."""
    __tablename__ = "machine_profiles"
    __table_args__ = (UniqueConstraint("organization_id", "name"),
                      CheckConstraint("kind in ('saw','planer','joinery_cnc','packing','other')", name="ck_machine_profiles_kind"),
                      CheckConstraint("status in ('unverified','verified')", name="ck_machine_profiles_status"),
                      CheckConstraint("(max_length_mm is null or max_length_mm > 0) and (max_width_mm is null or max_width_mm > 0)"
                                      " and (max_height_mm is null or max_height_mm > 0)", name="ck_machine_profiles_limits"))
    id: Mapped[uuid.UUID] = _pk()
    organization_id: Mapped[uuid.UUID] = _org_fk()
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    kind: Mapped[str] = mapped_column(String(20), nullable=False)
    max_length_mm: Mapped[Optional[float]] = mapped_column(Numeric(10, 2))
    max_width_mm: Mapped[Optional[float]] = mapped_column(Numeric(10, 2))
    max_height_mm: Mapped[Optional[float]] = mapped_column(Numeric(10, 2))
    supported_operations: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="unverified", server_default="unverified")
    verification_source: Mapped[Optional[str]] = mapped_column(Text)
    verified_by: Mapped[Optional[uuid.UUID]] = _user_fk()
    verified_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default="true")
    created_by: Mapped[Optional[uuid.UUID]] = _user_fk()
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))


class DesignApproval(Base):
    """Suunnitelman hyväksyntä (CLAUDE.md §14). Sidottu versioon + spec_hashiin; suunnitelman muutos mitätöi."""
    __tablename__ = "design_approvals"
    __table_args__ = (Index("ix_design_approvals_project", "project_id", "kind", "approved_at"),
                      CheckConstraint("kind in ('structural','manufacturing','customer')", name="ck_design_approvals_kind"))
    id: Mapped[uuid.UUID] = _pk()
    organization_id: Mapped[uuid.UUID] = _org_fk()
    project_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"),
                                                  nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    spec_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    kind: Mapped[str] = mapped_column(String(20), nullable=False)
    approver_user_id: Mapped[Optional[uuid.UUID]] = _user_fk()
    approver_name: Mapped[str] = mapped_column(String(200), nullable=False)
    qualification: Mapped[Optional[str]] = mapped_column(String(300))
    note: Mapped[Optional[str]] = mapped_column(Text)
    approved_at: Mapped[datetime] = _created()
    invalidated_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    invalidated_reason: Mapped[Optional[str]] = mapped_column(String(200))


class ProductionValidation(Base):
    """Valmistusvalidoinnin ajo (engine.production.validate_for_production) + ihmisen hyväksyntä."""
    __tablename__ = "production_validations"
    __table_args__ = (Index("ix_production_validations_project", "project_id", "created_at"),
                      CheckConstraint("status in ('passed','incomplete','failed')", name="ck_production_validations_status"))
    id: Mapped[uuid.UUID] = _pk()
    organization_id: Mapped[uuid.UUID] = _org_fk()
    project_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"),
                                                  nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    spec_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    machine_profile_id: Mapped[Optional[uuid.UUID]] = mapped_column(UUID(as_uuid=True),
                                                                    ForeignKey("machine_profiles.id", ondelete="SET NULL"))
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    checks: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, nullable=False)
    manual_checks: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    created_by: Mapped[Optional[uuid.UUID]] = _user_fk()
    created_at: Mapped[datetime] = _created()
    approved_by: Mapped[Optional[uuid.UUID]] = _user_fk()
    approved_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    manual_confirmed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")
    invalidated_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))


JOB_STATUSES = ("draft", "released", "in_progress", "on_hold", "completed", "cancelled")
STEP_KINDS = ("cutting", "planing", "machining", "quality", "packing", "loading")


class ProductionJob(Base):
    __tablename__ = "production_jobs"
    __table_args__ = (UniqueConstraint("organization_id", "number"),
                      Index("uq_production_jobs_order_active", "order_id", unique=True,
                            postgresql_where=text("status <> 'cancelled'")),
                      Index("ix_production_jobs_org_status", "organization_id", "status", "created_at"),
                      CheckConstraint("status in ('draft','released','in_progress','on_hold','completed','cancelled')",
                                      name="ck_production_jobs_status"))
    id: Mapped[uuid.UUID] = _pk()
    organization_id: Mapped[uuid.UUID] = _org_fk()
    number: Mapped[str] = mapped_column(String(40), nullable=False)
    order_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("orders.id", ondelete="RESTRICT"),
                                                nullable=False, index=True)
    project_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("projects.id", ondelete="RESTRICT"),
                                                  nullable=False, index=True)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    spec_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="draft", server_default="draft")
    note: Mapped[Optional[str]] = mapped_column(Text)
    planned_start: Mapped[Optional[date]] = mapped_column(Date)
    species: Mapped[Optional[str]] = mapped_column(String(20))
    cutting_plan: Mapped[Optional[dict[str, Any]]] = mapped_column(JSONB)      # varastopätkät huomioiva suunnitelma (varauksen hetki)
    packing_plan: Mapped[Optional[dict[str, Any]]] = mapped_column(JSONB)
    release_snapshot: Mapped[Optional[dict[str, Any]]] = mapped_column(JSONB)
    released_by: Mapped[Optional[uuid.UUID]] = _user_fk()
    released_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    hold_reason: Mapped[Optional[str]] = mapped_column(Text)
    cancel_reason: Mapped[Optional[str]] = mapped_column(Text)
    offcuts_returned_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    stock_issued_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    created_by: Mapped[Optional[uuid.UUID]] = _user_fk()
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))


class ProductionStep(Base):
    __tablename__ = "production_steps"
    __table_args__ = (UniqueConstraint("job_id", "kind"),
                      Index("ix_production_steps_queue", "machine_profile_id", "queue_position"),
                      CheckConstraint("status in ('pending','in_progress','done','skipped')", name="ck_production_steps_status"),
                      CheckConstraint("kind in ('cutting','planing','machining','quality','packing','loading')",
                                      name="ck_production_steps_kind"))
    id: Mapped[uuid.UUID] = _pk()
    job_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("production_jobs.id", ondelete="CASCADE"),
                                              nullable=False)
    organization_id: Mapped[uuid.UUID] = _org_fk()
    kind: Mapped[str] = mapped_column(String(20), nullable=False)
    seq: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="pending", server_default="pending")
    machine_profile_id: Mapped[Optional[uuid.UUID]] = mapped_column(UUID(as_uuid=True),
                                                                    ForeignKey("machine_profiles.id", ondelete="SET NULL"))
    queue_position: Mapped[Optional[int]] = mapped_column(Integer)
    estimated_minutes: Mapped[Optional[int]] = mapped_column(Integer)
    estimate_basis: Mapped[str] = mapped_column(String(20), nullable=False, default="simulated", server_default="simulated")
    started_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    started_by: Mapped[Optional[uuid.UUID]] = _user_fk()
    finished_by: Mapped[Optional[uuid.UUID]] = _user_fk()
    skip_reason: Mapped[Optional[str]] = mapped_column(Text)


class ProductionLabel(Base):
    """Hirren QR-tarra. token on satunnainen (ei arvattavissa), sisältö ei sisällä henkilötietoja."""
    __tablename__ = "production_labels"
    __table_args__ = (UniqueConstraint("job_id", "log_id"), UniqueConstraint("token"),
                      Index("ix_production_labels_job_order", "job_id", "assembly_order"))
    id: Mapped[uuid.UUID] = _pk()
    job_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("production_jobs.id", ondelete="CASCADE"),
                                              nullable=False)
    organization_id: Mapped[uuid.UUID] = _org_fk()
    token: Mapped[str] = mapped_column(String(32), nullable=False)
    log_id: Mapped[str] = mapped_column(String(100), nullable=False)
    number: Mapped[int] = mapped_column(Integer, nullable=False)
    floor_id: Mapped[str] = mapped_column(String(50), nullable=False)
    wall_id: Mapped[str] = mapped_column(String(50), nullable=False)
    course: Mapped[int] = mapped_column(Integer, nullable=False)
    assembly_order: Mapped[int] = mapped_column(Integer, nullable=False)
    profile_id: Mapped[str] = mapped_column(String(100), nullable=False)
    length_mm: Mapped[float] = mapped_column(Numeric(10, 2), nullable=False)
    created_at: Mapped[datetime] = _created()


class ProductionScan(Base):
    __tablename__ = "production_scans"
    __table_args__ = (UniqueConstraint("label_id", "step_kind"), Index("ix_production_scans_job", "job_id", "step_kind"))
    id: Mapped[uuid.UUID] = _pk()
    job_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("production_jobs.id", ondelete="CASCADE"),
                                              nullable=False)
    organization_id: Mapped[uuid.UUID] = _org_fk()
    label_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("production_labels.id", ondelete="CASCADE"),
                                                nullable=False)
    step_kind: Mapped[str] = mapped_column(String(20), nullable=False)
    user_id: Mapped[Optional[uuid.UUID]] = _user_fk()
    created_at: Mapped[datetime] = _created()


class ProductionEvent(Base):
    """Työn tapahtumaloki (tilasiirrot, vaiheet, skannaukset, varasto, laatu). Vain lisäys."""
    __tablename__ = "production_events"
    __table_args__ = (Index("ix_production_events_job", "job_id", "created_at"),)
    id: Mapped[uuid.UUID] = _pk()
    job_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("production_jobs.id", ondelete="CASCADE"),
                                              nullable=False)
    organization_id: Mapped[uuid.UUID] = _org_fk()
    kind: Mapped[str] = mapped_column(String(20), nullable=False)    # job | step | scan | stock | quality | logistics
    action: Mapped[str] = mapped_column(String(50), nullable=False)
    from_status: Mapped[Optional[str]] = mapped_column(String(20))
    to_status: Mapped[Optional[str]] = mapped_column(String(20))
    step_kind: Mapped[Optional[str]] = mapped_column(String(20))
    note: Mapped[Optional[str]] = mapped_column(Text)
    data: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    user_id: Mapped[Optional[uuid.UUID]] = _user_fk()
    created_at: Mapped[datetime] = _created()


class InventoryItem(Base):
    __tablename__ = "inventory_items"
    __table_args__ = (Index("ix_inventory_items_lookup", "organization_id", "raw_material_id", "length_mm"),
                      # BUG-037: erän tunniste uniikki (NULLit yhdistetty coalesce-lausekkeilla; migraatio 0007)
                      Index("uq_inventory_items_lot", "organization_id", "kind", text("coalesce(raw_material_id, '')"),
                            text("coalesce(profile_id, '')"), text("coalesce(species, '')"), "length_mm",
                            text("coalesce(location, '')"), text("coalesce(batch, '')"), "source", unique=True),
                      CheckConstraint("quantity_on_hand >= 0", name="ck_inventory_items_on_hand"),
                      CheckConstraint("quantity_reserved >= 0 and quantity_reserved <= quantity_on_hand",
                                      name="ck_inventory_items_reserved"),
                      CheckConstraint("length_mm > 0", name="ck_inventory_items_length"),
                      CheckConstraint("kind in ('raw','profile')", name="ck_inventory_items_kind"),
                      CheckConstraint("species is null or species in ('pine','spruce')", name="ck_inventory_items_species"),
                      CheckConstraint("source in ('purchase','offcut','adjustment')", name="ck_inventory_items_source"))
    id: Mapped[uuid.UUID] = _pk()
    organization_id: Mapped[uuid.UUID] = _org_fk()
    kind: Mapped[str] = mapped_column(String(10), nullable=False)
    raw_material_id: Mapped[Optional[str]] = mapped_column(String(100))
    profile_id: Mapped[Optional[str]] = mapped_column(String(100))
    species: Mapped[Optional[str]] = mapped_column(String(10))
    length_mm: Mapped[float] = mapped_column(Numeric(10, 2), nullable=False)
    quantity_on_hand: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    quantity_reserved: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    location: Mapped[Optional[str]] = mapped_column(String(100))
    batch: Mapped[Optional[str]] = mapped_column(String(100))
    source: Mapped[str] = mapped_column(String(20), nullable=False, default="purchase", server_default="purchase")
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))


class InventoryMovement(Base):
    """Varastotapahtuma (vain lisäys; korjaus = vastakirjaus). kind: receipt|reserve|unreserve|issue|scrap|return_offcut."""
    __tablename__ = "inventory_movements"
    __table_args__ = (Index("ix_inventory_movements_item", "item_id", "created_at"),
                      Index("ix_inventory_movements_org", "organization_id", "created_at"),
                      Index("uq_inventory_movements_idem", "organization_id", "idempotency_key", unique=True,
                            postgresql_where=text("idempotency_key is not null")),
                      CheckConstraint("quantity > 0", name="ck_inventory_movements_qty"),
                      CheckConstraint("kind in ('receipt','reserve','unreserve','issue','scrap','return_offcut')",
                                      name="ck_inventory_movements_kind"))
    id: Mapped[uuid.UUID] = _pk()
    seq: Mapped[int] = mapped_column(BigInteger, Identity(always=True), nullable=False, unique=True)
    organization_id: Mapped[uuid.UUID] = _org_fk()
    item_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("inventory_items.id", ondelete="RESTRICT"),
                                               nullable=False)
    kind: Mapped[str] = mapped_column(String(20), nullable=False)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    job_id: Mapped[Optional[uuid.UUID]] = mapped_column(UUID(as_uuid=True),
                                                        ForeignKey("production_jobs.id", ondelete="SET NULL"))
    reason: Mapped[Optional[str]] = mapped_column(Text)
    idempotency_key: Mapped[Optional[str]] = mapped_column(String(100))
    on_hand_after: Mapped[int] = mapped_column(Integer, nullable=False)
    reserved_after: Mapped[int] = mapped_column(Integer, nullable=False)
    user_id: Mapped[Optional[uuid.UUID]] = _user_fk()
    created_at: Mapped[datetime] = _created()


class InventoryReservation(Base):
    __tablename__ = "inventory_reservations"
    __table_args__ = (UniqueConstraint("job_id", "item_id"),
                      CheckConstraint("status in ('reserved','issued','released')", name="ck_inventory_reservations_status"),
                      CheckConstraint("quantity > 0", name="ck_inventory_reservations_qty"))
    id: Mapped[uuid.UUID] = _pk()
    organization_id: Mapped[uuid.UUID] = _org_fk()
    job_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("production_jobs.id", ondelete="CASCADE"),
                                              nullable=False)
    item_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("inventory_items.id", ondelete="RESTRICT"),
                                               nullable=False, index=True)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="reserved", server_default="reserved")
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))


class QualityInspection(Base):
    __tablename__ = "quality_inspections"
    __table_args__ = (Index("ix_quality_inspections_job", "job_id", "created_at"),
                      CheckConstraint("status in ('passed','failed','tolerance_missing','incomplete')",
                                      name="ck_quality_inspections_status"))
    id: Mapped[uuid.UUID] = _pk()
    organization_id: Mapped[uuid.UUID] = _org_fk()
    job_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("production_jobs.id", ondelete="CASCADE"),
                                              nullable=False)
    step_kind: Mapped[str] = mapped_column(String(20), nullable=False)
    label_id: Mapped[Optional[uuid.UUID]] = mapped_column(UUID(as_uuid=True),
                                                          ForeignKey("production_labels.id", ondelete="SET NULL"))
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    items: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, nullable=False)
    note: Mapped[Optional[str]] = mapped_column(Text)
    inspector_id: Mapped[Optional[uuid.UUID]] = _user_fk()
    created_at: Mapped[datetime] = _created()


class QualityDeviation(Base):
    __tablename__ = "quality_deviations"
    __table_args__ = (Index("ix_quality_deviations_job", "job_id", "status"),
                      CheckConstraint("status in ('open','rework','rejected','resolved')", name="ck_quality_deviations_status"),
                      CheckConstraint("severity in ('minor','major','critical')", name="ck_quality_deviations_severity"))
    id: Mapped[uuid.UUID] = _pk()
    organization_id: Mapped[uuid.UUID] = _org_fk()
    job_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("production_jobs.id", ondelete="CASCADE"),
                                              nullable=False)
    step_kind: Mapped[str] = mapped_column(String(20), nullable=False)
    label_id: Mapped[Optional[uuid.UUID]] = mapped_column(UUID(as_uuid=True),
                                                          ForeignKey("production_labels.id", ondelete="SET NULL"))
    inspection_id: Mapped[Optional[uuid.UUID]] = mapped_column(UUID(as_uuid=True),
                                                               ForeignKey("quality_inspections.id", ondelete="SET NULL"))
    description: Mapped[str] = mapped_column(Text, nullable=False)
    severity: Mapped[str] = mapped_column(String(10), nullable=False)
    status: Mapped[str] = mapped_column(String(10), nullable=False, default="open", server_default="open")
    disposition_note: Mapped[Optional[str]] = mapped_column(Text)
    resolution_note: Mapped[Optional[str]] = mapped_column(Text)
    reported_by: Mapped[Optional[uuid.UUID]] = _user_fk()
    decided_by: Mapped[Optional[uuid.UUID]] = _user_fk()
    resolved_by: Mapped[Optional[uuid.UUID]] = _user_fk()
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))


class ProductionLoad(Base):
    """Kuorma (kuormasuunnitelman rivi); shipment_id kytkee vaiheen 3 toimitukseen."""
    __tablename__ = "production_loads"
    __table_args__ = (UniqueConstraint("job_id", "load_no"),)
    id: Mapped[uuid.UUID] = _pk()
    organization_id: Mapped[uuid.UUID] = _org_fk()
    job_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("production_jobs.id", ondelete="CASCADE"),
                                              nullable=False)
    load_no: Mapped[int] = mapped_column(Integer, nullable=False)
    bundle_numbers: Mapped[list[int]] = mapped_column(JSONB, nullable=False)
    logs_count: Mapped[int] = mapped_column(Integer, nullable=False)
    max_length_mm: Mapped[float] = mapped_column(Numeric(10, 2), nullable=False)
    volume_m3: Mapped[float] = mapped_column(Numeric(12, 6), nullable=False)
    weight_kg: Mapped[Optional[float]] = mapped_column(Numeric(12, 3))
    over_limit: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")
    limits: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    shipment_id: Mapped[Optional[uuid.UUID]] = mapped_column(UUID(as_uuid=True),
                                                             ForeignKey("shipments.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = _created()


class Claim(Base):
    """Reklamaatio (tilaus / toimitus / hirsi). Asiakas tekee portaalista omalle tilaukselleen (customer_org_id)."""
    __tablename__ = "claims"
    __table_args__ = (UniqueConstraint("organization_id", "number"),
                      Index("ix_claims_org_status", "organization_id", "status", "created_at"),
                      Index("ix_claims_customer", "customer_org_id", "created_at"),
                      CheckConstraint("status in ('open','in_progress','resolved','rejected')", name="ck_claims_status"))
    id: Mapped[uuid.UUID] = _pk()
    organization_id: Mapped[uuid.UUID] = _org_fk()
    number: Mapped[str] = mapped_column(String(40), nullable=False)
    order_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("orders.id", ondelete="CASCADE"),
                                                nullable=False, index=True)
    shipment_id: Mapped[Optional[uuid.UUID]] = mapped_column(UUID(as_uuid=True),
                                                             ForeignKey("shipments.id", ondelete="SET NULL"))
    log_number: Mapped[Optional[int]] = mapped_column(Integer)
    customer_org_id: Mapped[Optional[uuid.UUID]] = mapped_column(UUID(as_uuid=True),
                                                                 ForeignKey("organizations.id", ondelete="SET NULL"))
    description: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="open", server_default="open")
    resolution: Mapped[Optional[str]] = mapped_column(Text)           # näkyy asiakkaalle
    internal_notes: Mapped[Optional[str]] = mapped_column(Text)       # vain valmistaja
    filed_via: Mapped[str] = mapped_column(String(20), nullable=False, default="staff", server_default="staff")
    created_by: Mapped[Optional[uuid.UUID]] = _user_fk()
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    resolved_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))


class ClaimEvent(Base):
    __tablename__ = "claim_events"
    __table_args__ = (Index("ix_claim_events_claim", "claim_id", "created_at"),)
    id: Mapped[uuid.UUID] = _pk()
    claim_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("claims.id", ondelete="CASCADE"),
                                                nullable=False)
    from_status: Mapped[Optional[str]] = mapped_column(String(20))
    to_status: Mapped[str] = mapped_column(String(20), nullable=False)
    note: Mapped[Optional[str]] = mapped_column(Text)               # näkyy asiakkaalle
    user_id: Mapped[Optional[uuid.UUID]] = _user_fk()
    created_at: Mapped[datetime] = _created()


# ------------------------------------------------------------------ vaihe 5: white label, upotus, markkinapaikka

class OrgBranding(Base):
    """Organisaation brändäys (white label). Julkinen vain kun `published`; sähköpostiallekirjoitus ei koskaan julkinen."""
    __tablename__ = "org_branding"
    organization_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("organizations.id",
                                                       ondelete="CASCADE"), primary_key=True)
    brand_name: Mapped[Optional[str]] = mapped_column(String(100))
    logo_url: Mapped[Optional[str]] = mapped_column(String(500))          # https-osoite (ulkoinen); tai ladattu kuva alla
    logo_data: Mapped[Optional[bytes]] = mapped_column(LargeBinary)       # ladattu kuva (png/jpeg/webp, max 200 kt)
    logo_content_type: Mapped[Optional[str]] = mapped_column(String(30))
    logo_sha256: Mapped[Optional[str]] = mapped_column(String(64))
    primary_color: Mapped[Optional[str]] = mapped_column(String(7))       # #RRGGBB
    secondary_color: Mapped[Optional[str]] = mapped_column(String(7))
    accent_color: Mapped[Optional[str]] = mapped_column(String(7))
    email_signature: Mapped[Optional[str]] = mapped_column(Text)          # vain sisäinen käyttö, ei julkisessa rajapinnassa
    published: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")
    updated_at: Mapped[datetime] = _created()


class OrgEmbedSettings(Base):
    """Upotettavan suunnittelijan asetukset: sallitut origin-osoitteet (CORS + CSP frame-ancestors)."""
    __tablename__ = "org_embed_settings"
    organization_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("organizations.id",
                                                       ondelete="CASCADE"), primary_key=True)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")
    allowed_origins: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    updated_at: Mapped[datetime] = _created()


class EmbedSession(Base):
    """Anonyymi luonnossessio. Token vain SHA-256-tiivisteenä; projekti kuuluu valmistajan organisaatiolle (source=embed)."""
    __tablename__ = "embed_sessions"
    __table_args__ = (Index("ix_embed_sessions_org_created", "organization_id", "created_at"),
                      Index("ix_embed_sessions_org_origin_created", "organization_id", "origin", "created_at"),
                      Index("ix_embed_sessions_expires", "expires_at"),
                      Index("ix_embed_sessions_org_kind_created", "organization_id", "kind", "created_at"),
                      CheckConstraint("kind in ('embed','configurator')", name="ck_embed_sessions_kind"),
                      UniqueConstraint("token_hash"))
    id: Mapped[uuid.UUID] = _pk()
    organization_id: Mapped[uuid.UUID] = _org_fk()
    project_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"),
                                                  nullable=False, index=True)
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    origin: Mapped[str] = mapped_column(String(300), nullable=False)
    ip_hash: Mapped[Optional[str]] = mapped_column(String(64))
    language: Mapped[str] = mapped_column(String(5), nullable=False, default="fi", server_default="fi")
    tool_calls: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    created_at: Mapped[datetime] = _created()
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    locked_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))   # lukittu liidin lähetyksen jälkeen
    # Konfiguraattori (docs/CONFIGURATOR.md): kind = embed | configurator; config = nykyiset valinnat, config_history =
    # kumoa/palauta-pinot ({"undo": [...], "redo": [...]}, enintään 20 kpl). Ei henkilötietoja.
    kind: Mapped[str] = mapped_column(String(20), nullable=False, default="embed", server_default="embed")
    config: Mapped[Optional[dict[str, Any]]] = mapped_column(JSONB)
    config_history: Mapped[Optional[dict[str, Any]]] = mapped_column(JSONB)


class EmbedLead(Base):
    """Tarjouspyyntö upotetusta suunnittelijasta (liidi valmistajalle). Ei hintoja eikä kustannuksia (D-011)."""
    __tablename__ = "embed_leads"
    __table_args__ = (Index("ix_embed_leads_queue", "organization_id", "status", "created_at"),
                      Index("ix_embed_leads_retention", "created_at", postgresql_where=text("anonymized_at is null")),
                      UniqueConstraint("session_id"),
                      CheckConstraint("status in ('new','in_progress','closed')", name="ck_embed_leads_status"),
                      CheckConstraint("source in ('embed','configurator')", name="ck_embed_leads_source"))
    id: Mapped[uuid.UUID] = _pk()
    organization_id: Mapped[uuid.UUID] = _org_fk()
    session_id: Mapped[Optional[uuid.UUID]] = mapped_column(UUID(as_uuid=True),
                                                            ForeignKey("embed_sessions.id", ondelete="SET NULL"))
    project_id: Mapped[Optional[uuid.UUID]] = mapped_column(UUID(as_uuid=True),
                                                            ForeignKey("projects.id", ondelete="SET NULL"))
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    spec_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    contact_name: Mapped[str] = mapped_column(String(200), nullable=False)
    contact_email: Mapped[str] = mapped_column(String(320), nullable=False)
    contact_phone: Mapped[Optional[str]] = mapped_column(String(50))
    message: Mapped[Optional[str]] = mapped_column(Text)
    country: Mapped[Optional[str]] = mapped_column(String(2))
    language: Mapped[str] = mapped_column(String(5), nullable=False, default="fi", server_default="fi")
    consent_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="new", server_default="new")
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    # SEC-049: henkilötiedot poistettu (owner-poisto tai säilytysaika); rivi säilyy välityskirjausta varten
    anonymized_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    # Konfiguraattori: lähde, toivottu toimituskuukausi (YYYY-MM), rakennuspaikkakunta (poistetaan anonymisoinnissa),
    # asiakkaan näkemät valinnat ja asiakashintaarvio (ei sisäisiä kustannuksia, D-011)
    source: Mapped[str] = mapped_column(String(20), nullable=False, default="embed", server_default="embed")
    desired_delivery_month: Mapped[Optional[str]] = mapped_column(String(7))
    site_municipality: Mapped[Optional[str]] = mapped_column(String(120))
    configuration: Mapped[Optional[dict[str, Any]]] = mapped_column(JSONB)
    price_estimate: Mapped[Optional[dict[str, Any]]] = mapped_column(JSONB)


class OrgConfiguratorSettings(Base):
    """Kuluttajakonfiguraattorin asetukset: käyttöönotto, hintojen näyttö (`configurator_show_prices`, oletus true,
    OQ-I-007) ja lisäorigin-osoitteet (CORS + session origin; globaali CORS_ORIGINS on aina sallittu)."""
    __tablename__ = "org_configurator_settings"
    organization_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("organizations.id",
                                                       ondelete="CASCADE"), primary_key=True)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")
    configurator_show_prices: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default="true")
    allowed_origins: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    updated_at: Mapped[datetime] = _created()


class ConfiguratorShare(Base):
    """Jaettava konfiguraatiolinkki. Kantaan vain koodin SHA-256-tiiviste; sisältö on valinnat (ei henkilötietoja)."""
    __tablename__ = "configurator_shares"
    __table_args__ = (Index("ix_configurator_shares_org_created", "organization_id", "created_at"),
                      Index("ix_configurator_shares_expires", "expires_at"),
                      UniqueConstraint("code_hash"))
    id: Mapped[uuid.UUID] = _pk()
    organization_id: Mapped[uuid.UUID] = _org_fk()
    session_id: Mapped[Optional[uuid.UUID]] = mapped_column(UUID(as_uuid=True),
                                                            ForeignKey("embed_sessions.id", ondelete="SET NULL"),
                                                            index=True)
    code_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    config: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    created_at: Mapped[datetime] = _created()
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class ManufacturerProfile(Base):
    """Julkinen valmistajaprofiili (markkinapaikan hakemisto). Näkyy vain kun listed = true (opt-in)."""
    __tablename__ = "manufacturer_profiles"
    __table_args__ = (Index("ix_manufacturer_profiles_listed", "listed", postgresql_where=text("listed")),)
    organization_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("organizations.id",
                                                       ondelete="CASCADE"), primary_key=True)
    listed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")
    description: Mapped[Optional[str]] = mapped_column(Text)
    website: Mapped[Optional[str]] = mapped_column(String(300))
    ships_to_countries: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    languages: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    updated_at: Mapped[datetime] = _created()


class MarketplaceReferral(Base):
    """Markkinapaikka-/upotusvälitysten kirjaus. EI maksuja eikä provisioveloitusta: commission_pct on aina null,
    kunnes omistaja päättää hinnoittelusta (OPEN_QUESTIONS.md)."""
    __tablename__ = "marketplace_referrals"
    __table_args__ = (Index("ix_marketplace_referrals_mfr", "manufacturer_org_id", "created_at"),
                      CheckConstraint("source in ('marketplace','embed')", name="ck_marketplace_referrals_source"))
    id: Mapped[uuid.UUID] = _pk()
    manufacturer_org_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("organizations.id",
                                                           ondelete="CASCADE"), nullable=False)
    requester_org_id: Mapped[Optional[uuid.UUID]] = mapped_column(UUID(as_uuid=True),
                                                                  ForeignKey("organizations.id", ondelete="SET NULL"))
    quote_request_id: Mapped[Optional[uuid.UUID]] = mapped_column(UUID(as_uuid=True),
                                                                  ForeignKey("quote_requests.id", ondelete="SET NULL"))
    lead_id: Mapped[Optional[uuid.UUID]] = mapped_column(UUID(as_uuid=True),
                                                         ForeignKey("embed_leads.id", ondelete="SET NULL"))
    source: Mapped[str] = mapped_column(String(20), nullable=False)
    country: Mapped[Optional[str]] = mapped_column(String(2))
    commission_pct: Mapped[Optional[float]] = mapped_column(Numeric(5, 2))     # aina null (ei veloitusta)
    created_at: Mapped[datetime] = _created()
