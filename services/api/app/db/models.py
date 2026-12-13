"""SQLAlchemy 2 -mallit (MVP-osajoukko CLAUDE.md §13:sta; ks. docs/DATABASE.md).

Moniasiakkuus: jokaisella liiketoimintarivillä on organization_id (suoraan tai projektin kautta), ja
jokainen kysely suodatetaan kutsujan organisaatiolla (app/services/access.py).
"""
from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Any, Optional

from sqlalchemy import (BigInteger, Boolean, CheckConstraint, Date, DateTime, ForeignKey, Identity, Index, Integer,
                        Numeric, String, Text, UniqueConstraint, func, text)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

ROLES = ("owner", "designer", "viewer", "customer")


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
    __table_args__ = (CheckConstraint("kind in ('manufacturer','customer','reseller')", name="ck_organizations_kind"),)
    id: Mapped[uuid.UUID] = _pk()
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    # manufacturer = valmistaja/myyjä (sisäinen AI-kanava owner/designer-rooleille), customer = asiakasorganisaatio
    kind: Mapped[str] = mapped_column(String(20), nullable=False, default="customer", server_default="customer")
    # vaihe 3: valmistaja ottaa vastaan tarjouspyyntöjä kuluttajilta (reseller-sopimus ohittaa tämän)
    accepts_quote_requests: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False,
                                                         server_default="false")
    created_at: Mapped[datetime] = _created()


class User(Base):
    __tablename__ = "users"
    id: Mapped[uuid.UUID] = _pk()
    email: Mapped[str] = mapped_column(String(320), nullable=False, unique=True)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    display_name: Mapped[Optional[str]] = mapped_column(String(200))
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default="true")
    # SEC-035: kutsulla luodun tilin sähköpostia ei ole varmennettu (kutsuja valitsee salasanan); muut true
    email_verified: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default="true")
    created_at: Mapped[datetime] = _created()


class Membership(Base):
    __tablename__ = "memberships"
    __table_args__ = (UniqueConstraint("user_id", "organization_id"),
                      CheckConstraint("role in ('owner','designer','viewer','customer')", name="ck_memberships_role"))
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
    id: Mapped[uuid.UUID] = _pk()
    organization_id: Mapped[uuid.UUID] = _org_fk()
    customer_id: Mapped[Optional[uuid.UUID]] = mapped_column(UUID(as_uuid=True),
                                                             ForeignKey("customers.id", ondelete="SET NULL"))
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    manufacturer: Mapped[str] = mapped_column(String(50), nullable=False, default="vaara", server_default="vaara")
    current_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    created_by: Mapped[Optional[uuid.UUID]] = _user_fk()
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
                      CheckConstraint("purpose in ('customer','reseller')", name="ck_portal_invitations_purpose"),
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
