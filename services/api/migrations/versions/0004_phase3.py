"""Vaihe 3: portaali (kutsut, jaot, kommentit), tarjouspyynnöt, tilaukset, toimitukset, jälleenmyyjäsopimukset.

Laajentaa organisaatiolajit (reseller), jäsenyysroolit (customer) ja tilausluonnoksen tilat (sent); lisää
quotations.decided_via. Downgrade muuntaa uudet arvot vanhoiksi (customer-jäsenyydet poistetaan, reseller → customer,
sent → approved).

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-13
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = '0004'
down_revision: Union[str, None] = '0003'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _swap_check(table: str, name: str, expr: str) -> None:
    op.drop_constraint(name, table, type_='check')
    op.create_check_constraint(name, table, expr)


def upgrade() -> None:
    op.create_table('reseller_agreements',
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('manufacturer_org_id', sa.UUID(), nullable=False),
    sa.Column('reseller_org_id', sa.UUID(), nullable=False),
    sa.Column('commission_pct', sa.Numeric(precision=5, scale=2), nullable=False),
    sa.Column('active', sa.Boolean(), server_default='true', nullable=False),
    sa.Column('created_by', sa.UUID(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=True),
    sa.CheckConstraint('commission_pct >= 0 and commission_pct <= 100', name='ck_reseller_agreements_pct'),
    sa.ForeignKeyConstraint(['created_by'], ['users.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['manufacturer_org_id'], ['organizations.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['reseller_org_id'], ['organizations.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('manufacturer_org_id', 'reseller_org_id')
    )
    op.create_index(op.f('ix_reseller_agreements_manufacturer_org_id'), 'reseller_agreements', ['manufacturer_org_id'], unique=False)
    op.create_index(op.f('ix_reseller_agreements_reseller_org_id'), 'reseller_agreements', ['reseller_org_id'], unique=False)
    op.create_table('portal_invitations',
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('organization_id', sa.UUID(), nullable=False),
    sa.Column('invited_by', sa.UUID(), nullable=True),
    sa.Column('purpose', sa.String(length=20), nullable=False),
    sa.Column('kind', sa.String(length=20), nullable=False),
    sa.Column('email', sa.String(length=320), nullable=False),
    sa.Column('name', sa.String(length=200), nullable=True),
    sa.Column('organization_name', sa.String(length=200), nullable=True),
    sa.Column('project_id', sa.UUID(), nullable=True),
    sa.Column('customer_id', sa.UUID(), nullable=True),
    sa.Column('target_org_id', sa.UUID(), nullable=True),
    sa.Column('commission_pct', sa.Numeric(precision=5, scale=2), nullable=True),
    sa.Column('token_hash', sa.String(length=64), nullable=False),
    sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('accepted_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('accepted_user_id', sa.UUID(), nullable=True),
    sa.Column('created_org_id', sa.UUID(), nullable=True),
    sa.Column('revoked_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("kind in ('individual','organization')", name='ck_portal_invitations_kind'),
    sa.CheckConstraint("purpose in ('customer','reseller')", name='ck_portal_invitations_purpose'),
    sa.ForeignKeyConstraint(['accepted_user_id'], ['users.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['created_org_id'], ['organizations.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['customer_id'], ['customers.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['invited_by'], ['users.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['project_id'], ['projects.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['target_org_id'], ['organizations.id'], ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('token_hash')
    )
    op.create_index('ix_portal_invitations_org_created', 'portal_invitations', ['organization_id', 'created_at'], unique=False)
    op.create_index(op.f('ix_portal_invitations_organization_id'), 'portal_invitations', ['organization_id'], unique=False)
    op.create_table('project_comments',
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('project_id', sa.UUID(), nullable=False),
    sa.Column('organization_id', sa.UUID(), nullable=False),
    sa.Column('author_user_id', sa.UUID(), nullable=True),
    sa.Column('author_org_id', sa.UUID(), nullable=True),
    sa.Column('author_kind', sa.String(length=10), nullable=False),
    sa.Column('body', sa.Text(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("author_kind in ('staff','customer')", name='ck_project_comments_kind'),
    sa.ForeignKeyConstraint(['author_org_id'], ['organizations.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['author_user_id'], ['users.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['project_id'], ['projects.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_project_comments_organization_id'), 'project_comments', ['organization_id'], unique=False)
    op.create_index('ix_project_comments_project_created', 'project_comments', ['project_id', 'created_at'], unique=False)
    op.create_table('project_shares',
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('project_id', sa.UUID(), nullable=False),
    sa.Column('owner_org_id', sa.UUID(), nullable=False),
    sa.Column('customer_org_id', sa.UUID(), nullable=False),
    sa.Column('role', sa.String(length=20), server_default='customer', nullable=False),
    sa.Column('shared_by', sa.UUID(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('revoked_at', sa.DateTime(timezone=True), nullable=True),
    sa.CheckConstraint("role in ('customer')", name='ck_project_shares_role'),
    sa.ForeignKeyConstraint(['customer_org_id'], ['organizations.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['owner_org_id'], ['organizations.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['project_id'], ['projects.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['shared_by'], ['users.id'], ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('project_id', 'customer_org_id')
    )
    op.create_index(op.f('ix_project_shares_customer_org_id'), 'project_shares', ['customer_org_id'], unique=False)
    op.create_index(op.f('ix_project_shares_owner_org_id'), 'project_shares', ['owner_org_id'], unique=False)
    op.create_index(op.f('ix_project_shares_project_id'), 'project_shares', ['project_id'], unique=False)
    op.create_table('quote_requests',
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('organization_id', sa.UUID(), nullable=False),
    sa.Column('number', sa.String(length=40), nullable=False),
    sa.Column('project_id', sa.UUID(), nullable=False),
    sa.Column('source_project_id', sa.UUID(), nullable=True),
    sa.Column('version', sa.Integer(), nullable=False),
    sa.Column('spec_hash', sa.String(length=64), nullable=False),
    sa.Column('requester_org_id', sa.UUID(), nullable=False),
    sa.Column('requester_user_id', sa.UUID(), nullable=True),
    sa.Column('reseller_org_id', sa.UUID(), nullable=True),
    sa.Column('customer_id', sa.UUID(), nullable=True),
    sa.Column('customer_name', sa.String(length=200), nullable=True),
    sa.Column('message', sa.Text(), nullable=True),
    sa.Column('status', sa.String(length=20), server_default='new', nullable=False),
    sa.Column('assigned_to', sa.UUID(), nullable=True),
    sa.Column('quotation_id', sa.UUID(), nullable=True),
    sa.Column('closed_reason', sa.String(length=30), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('closed_at', sa.DateTime(timezone=True), nullable=True),
    sa.CheckConstraint("status in ('new','in_progress','quoted','closed')", name='ck_quote_requests_status'),
    sa.ForeignKeyConstraint(['assigned_to'], ['users.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['customer_id'], ['customers.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['project_id'], ['projects.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['quotation_id'], ['quotations.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['requester_org_id'], ['organizations.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['requester_user_id'], ['users.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['reseller_org_id'], ['organizations.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['source_project_id'], ['projects.id'], ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('organization_id', 'number')
    )
    op.create_index(op.f('ix_quote_requests_organization_id'), 'quote_requests', ['organization_id'], unique=False)
    op.create_index(op.f('ix_quote_requests_project_id'), 'quote_requests', ['project_id'], unique=False)
    op.create_index('ix_quote_requests_queue', 'quote_requests', ['organization_id', 'status', 'created_at'], unique=False)
    op.create_index(op.f('ix_quote_requests_requester_org_id'), 'quote_requests', ['requester_org_id'], unique=False)
    op.create_table('orders',
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('organization_id', sa.UUID(), nullable=False),
    sa.Column('number', sa.String(length=40), nullable=False),
    sa.Column('project_id', sa.UUID(), nullable=False),
    sa.Column('quotation_id', sa.UUID(), nullable=False),
    sa.Column('quote_request_id', sa.UUID(), nullable=True),
    sa.Column('reseller_org_id', sa.UUID(), nullable=True),
    sa.Column('version', sa.Integer(), nullable=False),
    sa.Column('spec_hash', sa.String(length=64), nullable=False),
    sa.Column('status', sa.String(length=20), server_default='draft', nullable=False),
    sa.Column('currency', sa.String(length=3), server_default='EUR', nullable=False),
    sa.Column('net_cents', sa.BigInteger(), nullable=False),
    sa.Column('vat_cents', sa.BigInteger(), nullable=False),
    sa.Column('gross_cents', sa.BigInteger(), nullable=False),
    sa.Column('contains_example_prices', sa.Boolean(), nullable=False),
    sa.Column('customer_name', sa.String(length=200), nullable=True),
    sa.Column('delivery_address', postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    sa.Column('notes', sa.Text(), nullable=True),
    sa.Column('commission_pct', sa.Numeric(precision=5, scale=2), nullable=True),
    sa.Column('commission_cents', sa.BigInteger(), server_default='0', nullable=False),
    sa.Column('purchase_order_id', sa.UUID(), nullable=True),
    sa.Column('created_by', sa.UUID(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('confirmed_by', sa.UUID(), nullable=True),
    sa.Column('confirmed_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('cancel_reason', sa.Text(), nullable=True),
    sa.CheckConstraint("status in ('draft','confirmed','in_production','delivered','completed','cancelled')", name='ck_orders_status'),
    sa.ForeignKeyConstraint(['confirmed_by'], ['users.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['created_by'], ['users.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['project_id'], ['projects.id'], ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['purchase_order_id'], ['purchase_orders.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['quotation_id'], ['quotations.id'], ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['quote_request_id'], ['quote_requests.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['reseller_org_id'], ['organizations.id'], ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('organization_id', 'number')
    )
    op.create_index('ix_orders_org_status_created', 'orders', ['organization_id', 'status', 'created_at'], unique=False)
    op.create_index(op.f('ix_orders_organization_id'), 'orders', ['organization_id'], unique=False)
    op.create_index(op.f('ix_orders_project_id'), 'orders', ['project_id'], unique=False)
    op.create_index('ix_orders_reseller', 'orders', ['reseller_org_id', 'created_at'], unique=False)
    op.create_index('uq_orders_quotation_active', 'orders', ['quotation_id'], unique=True, postgresql_where=sa.text("status <> 'cancelled'"))
    op.create_table('shipments',
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('order_id', sa.UUID(), nullable=False),
    sa.Column('organization_id', sa.UUID(), nullable=False),
    sa.Column('planned_date', sa.Date(), nullable=True),
    sa.Column('delivery_address', postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    sa.Column('status', sa.String(length=20), server_default='planned', nullable=False),
    sa.Column('tracking_note', sa.Text(), nullable=True),
    sa.Column('dispatched_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('delivered_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('created_by', sa.UUID(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=True),
    sa.CheckConstraint("status in ('planned','dispatched','delivered','cancelled')", name='ck_shipments_status'),
    sa.ForeignKeyConstraint(['created_by'], ['users.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['order_id'], ['orders.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_shipments_order_id'), 'shipments', ['order_id'], unique=False)
    op.create_index(op.f('ix_shipments_organization_id'), 'shipments', ['organization_id'], unique=False)
    op.create_table('order_events',
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('order_id', sa.UUID(), nullable=False),
    sa.Column('shipment_id', sa.UUID(), nullable=True),
    sa.Column('kind', sa.String(length=10), nullable=False),
    sa.Column('from_status', sa.String(length=20), nullable=True),
    sa.Column('to_status', sa.String(length=20), nullable=False),
    sa.Column('note', sa.Text(), nullable=True),
    sa.Column('user_id', sa.UUID(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("kind in ('order','shipment')", name='ck_order_events_kind'),
    sa.ForeignKeyConstraint(['order_id'], ['orders.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['shipment_id'], ['shipments.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_order_events_order_created', 'order_events', ['order_id', 'created_at'], unique=False)
    op.add_column('organizations', sa.Column('accepts_quote_requests', sa.Boolean(), server_default='false', nullable=False))
    op.add_column('purchase_orders', sa.Column('sent_by', sa.UUID(), nullable=True))
    op.add_column('purchase_orders', sa.Column('sent_at', sa.DateTime(timezone=True), nullable=True))
    op.create_foreign_key('purchase_orders_sent_by_fkey', 'purchase_orders', 'users', ['sent_by'], ['id'],
                          ondelete='SET NULL')
    _swap_check('organizations', 'ck_organizations_kind', "kind in ('manufacturer','customer','reseller')")
    _swap_check('memberships', 'ck_memberships_role', "role in ('owner','designer','viewer','customer')")
    _swap_check('purchase_orders', 'ck_purchase_orders_status', "status in ('draft','stale','approved','sent')")
    op.add_column('quotations', sa.Column('decided_via', sa.String(length=20), nullable=True))


def downgrade() -> None:
    op.drop_column('quotations', 'decided_via')
    op.execute("UPDATE purchase_orders SET status = 'approved' WHERE status = 'sent'")
    _swap_check('purchase_orders', 'ck_purchase_orders_status', "status in ('draft','stale','approved')")
    op.execute("DELETE FROM memberships WHERE role = 'customer'")
    _swap_check('memberships', 'ck_memberships_role', "role in ('owner','designer','viewer')")
    op.execute("UPDATE organizations SET kind = 'customer' WHERE kind = 'reseller'")
    _swap_check('organizations', 'ck_organizations_kind', "kind in ('manufacturer','customer')")
    op.drop_constraint('purchase_orders_sent_by_fkey', 'purchase_orders', type_='foreignkey')
    op.drop_column('purchase_orders', 'sent_at')
    op.drop_column('purchase_orders', 'sent_by')
    op.drop_column('organizations', 'accepts_quote_requests')
    op.drop_index('ix_order_events_order_created', table_name='order_events')
    op.drop_table('order_events')
    op.drop_index(op.f('ix_shipments_organization_id'), table_name='shipments')
    op.drop_index(op.f('ix_shipments_order_id'), table_name='shipments')
    op.drop_table('shipments')
    op.drop_index('uq_orders_quotation_active', table_name='orders', postgresql_where=sa.text("status <> 'cancelled'"))
    op.drop_index('ix_orders_reseller', table_name='orders')
    op.drop_index(op.f('ix_orders_project_id'), table_name='orders')
    op.drop_index(op.f('ix_orders_organization_id'), table_name='orders')
    op.drop_index('ix_orders_org_status_created', table_name='orders')
    op.drop_table('orders')
    op.drop_index(op.f('ix_quote_requests_requester_org_id'), table_name='quote_requests')
    op.drop_index('ix_quote_requests_queue', table_name='quote_requests')
    op.drop_index(op.f('ix_quote_requests_project_id'), table_name='quote_requests')
    op.drop_index(op.f('ix_quote_requests_organization_id'), table_name='quote_requests')
    op.drop_table('quote_requests')
    op.drop_index(op.f('ix_project_shares_project_id'), table_name='project_shares')
    op.drop_index(op.f('ix_project_shares_owner_org_id'), table_name='project_shares')
    op.drop_index(op.f('ix_project_shares_customer_org_id'), table_name='project_shares')
    op.drop_table('project_shares')
    op.drop_index('ix_project_comments_project_created', table_name='project_comments')
    op.drop_index(op.f('ix_project_comments_organization_id'), table_name='project_comments')
    op.drop_table('project_comments')
    op.drop_index(op.f('ix_portal_invitations_organization_id'), table_name='portal_invitations')
    op.drop_index('ix_portal_invitations_org_created', table_name='portal_invitations')
    op.drop_table('portal_invitations')
    op.drop_index(op.f('ix_reseller_agreements_reseller_org_id'), table_name='reseller_agreements')
    op.drop_index(op.f('ix_reseller_agreements_manufacturer_org_id'), table_name='reseller_agreements')
    op.drop_table('reseller_agreements')
