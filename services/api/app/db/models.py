"""SQLAlchemy 2 -mallit (MVP-osajoukko CLAUDE.md §13:sta; ks. docs/DATABASE.md).

Moniasiakkuus: jokaisella liiketoimintarivillä on organization_id (suoraan tai projektin kautta), ja
jokainen kysely suodatetaan kutsujan organisaatiolla (app/services/access.py).
"""
from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Any, Optional

from sqlalchemy import (BigInteger, Boolean, CheckConstraint, Date, DateTime, ForeignKey, Identity, Index, Integer,
                        Numeric, String, Text, UniqueConstraint, func)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

ROLES = ("owner", "designer", "viewer")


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
    __table_args__ = (CheckConstraint("kind in ('manufacturer','customer')", name="ck_organizations_kind"),)
    id: Mapped[uuid.UUID] = _pk()
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    # manufacturer = valmistaja/myyjä (sisäinen AI-kanava owner/designer-rooleille), customer = asiakasorganisaatio
    kind: Mapped[str] = mapped_column(String(20), nullable=False, default="customer", server_default="customer")
    created_at: Mapped[datetime] = _created()


class User(Base):
    __tablename__ = "users"
    id: Mapped[uuid.UUID] = _pk()
    email: Mapped[str] = mapped_column(String(320), nullable=False, unique=True)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    display_name: Mapped[Optional[str]] = mapped_column(String(200))
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default="true")
    created_at: Mapped[datetime] = _created()


class Membership(Base):
    __tablename__ = "memberships"
    __table_args__ = (UniqueConstraint("user_id", "organization_id"),
                      CheckConstraint("role in ('owner','designer','viewer')", name="ck_memberships_role"))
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


class PurchaseOrder(Base):
    """Tilausluonnos valmistajalle. Ei koskaan lähetetä automaattisesti (CLAUDE.md §7, §22)."""
    __tablename__ = "purchase_orders"
    __table_args__ = (UniqueConstraint("organization_id", "number"),
                      CheckConstraint("status in ('draft','stale','approved')", name="ck_purchase_orders_status"))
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
