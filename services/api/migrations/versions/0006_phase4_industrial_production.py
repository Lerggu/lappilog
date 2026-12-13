"""Vaihe 4: teollinen valmistus (tuotantotyöt, konejonot, varasto, QR-tarrat, laadunvalvonta, kuormat, reklamaatiot).

Uudet taulut: machine_profiles, design_approvals, production_validations, production_jobs, production_steps,
production_labels, production_scans, production_events, inventory_items, inventory_movements, inventory_reservations,
quality_inspections, quality_deviations, production_loads, claims, claim_events. Laajentaa jäsenyysroolit (production)
ja kutsun käyttötarkoitukset (production). Downgrade poistaa uudet taulut sekä `production`-jäsenyydet ja -kutsut
(tuotantodata menetetään).

Revision ID: 0006
Revises: 0005
Create Date: 2026-12-13
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = '0006'
down_revision: Union[str, None] = '0005'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _swap_check(table: str, name: str, expr: str) -> None:
    op.drop_constraint(name, table, type_='check')
    op.create_check_constraint(name, table, expr)


def upgrade() -> None:
    _swap_check('memberships', 'ck_memberships_role', "role in ('owner','designer','viewer','customer','production')")
    _swap_check('portal_invitations', 'ck_portal_invitations_purpose', "purpose in ('customer','reseller','production')")
    op.create_table('inventory_items',
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('organization_id', sa.UUID(), nullable=False),
    sa.Column('kind', sa.String(length=10), nullable=False),
    sa.Column('raw_material_id', sa.String(length=100), nullable=True),
    sa.Column('profile_id', sa.String(length=100), nullable=True),
    sa.Column('species', sa.String(length=10), nullable=True),
    sa.Column('length_mm', sa.Numeric(precision=10, scale=2), nullable=False),
    sa.Column('quantity_on_hand', sa.Integer(), server_default='0', nullable=False),
    sa.Column('quantity_reserved', sa.Integer(), server_default='0', nullable=False),
    sa.Column('location', sa.String(length=100), nullable=True),
    sa.Column('batch', sa.String(length=100), nullable=True),
    sa.Column('source', sa.String(length=20), server_default='purchase', nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=True),
    sa.CheckConstraint("kind in ('raw','profile')", name='ck_inventory_items_kind'),
    sa.CheckConstraint("source in ('purchase','offcut','adjustment')", name='ck_inventory_items_source'),
    sa.CheckConstraint("species is null or species in ('pine','spruce')", name='ck_inventory_items_species'),
    sa.CheckConstraint('length_mm > 0', name='ck_inventory_items_length'),
    sa.CheckConstraint('quantity_on_hand >= 0', name='ck_inventory_items_on_hand'),
    sa.CheckConstraint('quantity_reserved >= 0 and quantity_reserved <= quantity_on_hand', name='ck_inventory_items_reserved'),
    sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_inventory_items_lookup', 'inventory_items', ['organization_id', 'raw_material_id', 'length_mm'], unique=False)
    op.create_index(op.f('ix_inventory_items_organization_id'), 'inventory_items', ['organization_id'], unique=False)
    op.create_table('machine_profiles',
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('organization_id', sa.UUID(), nullable=False),
    sa.Column('name', sa.String(length=200), nullable=False),
    sa.Column('kind', sa.String(length=20), nullable=False),
    sa.Column('max_length_mm', sa.Numeric(precision=10, scale=2), nullable=True),
    sa.Column('max_width_mm', sa.Numeric(precision=10, scale=2), nullable=True),
    sa.Column('max_height_mm', sa.Numeric(precision=10, scale=2), nullable=True),
    sa.Column('supported_operations', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('status', sa.String(length=20), server_default='unverified', nullable=False),
    sa.Column('verification_source', sa.Text(), nullable=True),
    sa.Column('verified_by', sa.UUID(), nullable=True),
    sa.Column('verified_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('active', sa.Boolean(), server_default='true', nullable=False),
    sa.Column('created_by', sa.UUID(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=True),
    sa.CheckConstraint("kind in ('saw','planer','joinery_cnc','packing','other')", name='ck_machine_profiles_kind'),
    sa.CheckConstraint("status in ('unverified','verified')", name='ck_machine_profiles_status'),
    sa.CheckConstraint('(max_length_mm is null or max_length_mm > 0) and (max_width_mm is null or max_width_mm > 0) and (max_height_mm is null or max_height_mm > 0)', name='ck_machine_profiles_limits'),
    sa.ForeignKeyConstraint(['created_by'], ['users.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['verified_by'], ['users.id'], ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('organization_id', 'name')
    )
    op.create_index(op.f('ix_machine_profiles_organization_id'), 'machine_profiles', ['organization_id'], unique=False)
    op.create_table('design_approvals',
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('organization_id', sa.UUID(), nullable=False),
    sa.Column('project_id', sa.UUID(), nullable=False),
    sa.Column('version', sa.Integer(), nullable=False),
    sa.Column('spec_hash', sa.String(length=64), nullable=False),
    sa.Column('kind', sa.String(length=20), nullable=False),
    sa.Column('approver_user_id', sa.UUID(), nullable=True),
    sa.Column('approver_name', sa.String(length=200), nullable=False),
    sa.Column('qualification', sa.String(length=300), nullable=True),
    sa.Column('note', sa.Text(), nullable=True),
    sa.Column('approved_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('invalidated_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('invalidated_reason', sa.String(length=200), nullable=True),
    sa.CheckConstraint("kind in ('structural','manufacturing','customer')", name='ck_design_approvals_kind'),
    sa.ForeignKeyConstraint(['approver_user_id'], ['users.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['project_id'], ['projects.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_design_approvals_organization_id'), 'design_approvals', ['organization_id'], unique=False)
    op.create_index('ix_design_approvals_project', 'design_approvals', ['project_id', 'kind', 'approved_at'], unique=False)
    op.create_table('production_validations',
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('organization_id', sa.UUID(), nullable=False),
    sa.Column('project_id', sa.UUID(), nullable=False),
    sa.Column('version', sa.Integer(), nullable=False),
    sa.Column('spec_hash', sa.String(length=64), nullable=False),
    sa.Column('machine_profile_id', sa.UUID(), nullable=True),
    sa.Column('status', sa.String(length=20), nullable=False),
    sa.Column('checks', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('manual_checks', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('created_by', sa.UUID(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('approved_by', sa.UUID(), nullable=True),
    sa.Column('approved_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('manual_confirmed', sa.Boolean(), server_default='false', nullable=False),
    sa.Column('invalidated_at', sa.DateTime(timezone=True), nullable=True),
    sa.CheckConstraint("status in ('passed','incomplete','failed')", name='ck_production_validations_status'),
    sa.ForeignKeyConstraint(['approved_by'], ['users.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['created_by'], ['users.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['machine_profile_id'], ['machine_profiles.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['project_id'], ['projects.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_production_validations_organization_id'), 'production_validations', ['organization_id'], unique=False)
    op.create_index('ix_production_validations_project', 'production_validations', ['project_id', 'created_at'], unique=False)
    op.create_table('production_jobs',
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('organization_id', sa.UUID(), nullable=False),
    sa.Column('number', sa.String(length=40), nullable=False),
    sa.Column('order_id', sa.UUID(), nullable=False),
    sa.Column('project_id', sa.UUID(), nullable=False),
    sa.Column('version', sa.Integer(), nullable=False),
    sa.Column('spec_hash', sa.String(length=64), nullable=False),
    sa.Column('status', sa.String(length=20), server_default='draft', nullable=False),
    sa.Column('note', sa.Text(), nullable=True),
    sa.Column('planned_start', sa.Date(), nullable=True),
    sa.Column('species', sa.String(length=20), nullable=True),
    sa.Column('cutting_plan', postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    sa.Column('packing_plan', postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    sa.Column('release_snapshot', postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    sa.Column('released_by', sa.UUID(), nullable=True),
    sa.Column('released_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('hold_reason', sa.Text(), nullable=True),
    sa.Column('cancel_reason', sa.Text(), nullable=True),
    sa.Column('offcuts_returned_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('stock_issued_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('completed_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('created_by', sa.UUID(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=True),
    sa.CheckConstraint("status in ('draft','released','in_progress','on_hold','completed','cancelled')", name='ck_production_jobs_status'),
    sa.ForeignKeyConstraint(['created_by'], ['users.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['order_id'], ['orders.id'], ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['project_id'], ['projects.id'], ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['released_by'], ['users.id'], ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('organization_id', 'number')
    )
    op.create_index(op.f('ix_production_jobs_order_id'), 'production_jobs', ['order_id'], unique=False)
    op.create_index('ix_production_jobs_org_status', 'production_jobs', ['organization_id', 'status', 'created_at'], unique=False)
    op.create_index(op.f('ix_production_jobs_organization_id'), 'production_jobs', ['organization_id'], unique=False)
    op.create_index(op.f('ix_production_jobs_project_id'), 'production_jobs', ['project_id'], unique=False)
    op.create_index('uq_production_jobs_order_active', 'production_jobs', ['order_id'], unique=True, postgresql_where=sa.text("status <> 'cancelled'"))
    op.create_table('claims',
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('organization_id', sa.UUID(), nullable=False),
    sa.Column('number', sa.String(length=40), nullable=False),
    sa.Column('order_id', sa.UUID(), nullable=False),
    sa.Column('shipment_id', sa.UUID(), nullable=True),
    sa.Column('log_number', sa.Integer(), nullable=True),
    sa.Column('customer_org_id', sa.UUID(), nullable=True),
    sa.Column('description', sa.Text(), nullable=False),
    sa.Column('status', sa.String(length=20), server_default='open', nullable=False),
    sa.Column('resolution', sa.Text(), nullable=True),
    sa.Column('internal_notes', sa.Text(), nullable=True),
    sa.Column('filed_via', sa.String(length=20), server_default='staff', nullable=False),
    sa.Column('created_by', sa.UUID(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('resolved_at', sa.DateTime(timezone=True), nullable=True),
    sa.CheckConstraint("status in ('open','in_progress','resolved','rejected')", name='ck_claims_status'),
    sa.ForeignKeyConstraint(['created_by'], ['users.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['customer_org_id'], ['organizations.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['order_id'], ['orders.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['shipment_id'], ['shipments.id'], ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('organization_id', 'number')
    )
    op.create_index('ix_claims_customer', 'claims', ['customer_org_id', 'created_at'], unique=False)
    op.create_index(op.f('ix_claims_order_id'), 'claims', ['order_id'], unique=False)
    op.create_index('ix_claims_org_status', 'claims', ['organization_id', 'status', 'created_at'], unique=False)
    op.create_index(op.f('ix_claims_organization_id'), 'claims', ['organization_id'], unique=False)
    op.create_table('inventory_movements',
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('seq', sa.BigInteger(), sa.Identity(always=True), nullable=False),
    sa.Column('organization_id', sa.UUID(), nullable=False),
    sa.Column('item_id', sa.UUID(), nullable=False),
    sa.Column('kind', sa.String(length=20), nullable=False),
    sa.Column('quantity', sa.Integer(), nullable=False),
    sa.Column('job_id', sa.UUID(), nullable=True),
    sa.Column('reason', sa.Text(), nullable=True),
    sa.Column('idempotency_key', sa.String(length=100), nullable=True),
    sa.Column('on_hand_after', sa.Integer(), nullable=False),
    sa.Column('reserved_after', sa.Integer(), nullable=False),
    sa.Column('user_id', sa.UUID(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("kind in ('receipt','reserve','unreserve','issue','scrap','return_offcut')", name='ck_inventory_movements_kind'),
    sa.CheckConstraint('quantity > 0', name='ck_inventory_movements_qty'),
    sa.ForeignKeyConstraint(['item_id'], ['inventory_items.id'], ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['job_id'], ['production_jobs.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('seq')
    )
    op.create_index('ix_inventory_movements_item', 'inventory_movements', ['item_id', 'created_at'], unique=False)
    op.create_index('ix_inventory_movements_org', 'inventory_movements', ['organization_id', 'created_at'], unique=False)
    op.create_index(op.f('ix_inventory_movements_organization_id'), 'inventory_movements', ['organization_id'], unique=False)
    op.create_index('uq_inventory_movements_idem', 'inventory_movements', ['organization_id', 'idempotency_key'], unique=True, postgresql_where=sa.text('idempotency_key is not null'))
    op.create_table('inventory_reservations',
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('organization_id', sa.UUID(), nullable=False),
    sa.Column('job_id', sa.UUID(), nullable=False),
    sa.Column('item_id', sa.UUID(), nullable=False),
    sa.Column('quantity', sa.Integer(), nullable=False),
    sa.Column('status', sa.String(length=20), server_default='reserved', nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=True),
    sa.CheckConstraint("status in ('reserved','issued','released')", name='ck_inventory_reservations_status'),
    sa.CheckConstraint('quantity > 0', name='ck_inventory_reservations_qty'),
    sa.ForeignKeyConstraint(['item_id'], ['inventory_items.id'], ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['job_id'], ['production_jobs.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('job_id', 'item_id')
    )
    op.create_index(op.f('ix_inventory_reservations_item_id'), 'inventory_reservations', ['item_id'], unique=False)
    op.create_index(op.f('ix_inventory_reservations_organization_id'), 'inventory_reservations', ['organization_id'], unique=False)
    op.create_table('production_events',
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('job_id', sa.UUID(), nullable=False),
    sa.Column('organization_id', sa.UUID(), nullable=False),
    sa.Column('kind', sa.String(length=20), nullable=False),
    sa.Column('action', sa.String(length=50), nullable=False),
    sa.Column('from_status', sa.String(length=20), nullable=True),
    sa.Column('to_status', sa.String(length=20), nullable=True),
    sa.Column('step_kind', sa.String(length=20), nullable=True),
    sa.Column('note', sa.Text(), nullable=True),
    sa.Column('data', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('user_id', sa.UUID(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['job_id'], ['production_jobs.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_production_events_job', 'production_events', ['job_id', 'created_at'], unique=False)
    op.create_index(op.f('ix_production_events_organization_id'), 'production_events', ['organization_id'], unique=False)
    op.create_table('production_labels',
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('job_id', sa.UUID(), nullable=False),
    sa.Column('organization_id', sa.UUID(), nullable=False),
    sa.Column('token', sa.String(length=32), nullable=False),
    sa.Column('log_id', sa.String(length=100), nullable=False),
    sa.Column('number', sa.Integer(), nullable=False),
    sa.Column('floor_id', sa.String(length=50), nullable=False),
    sa.Column('wall_id', sa.String(length=50), nullable=False),
    sa.Column('course', sa.Integer(), nullable=False),
    sa.Column('assembly_order', sa.Integer(), nullable=False),
    sa.Column('profile_id', sa.String(length=100), nullable=False),
    sa.Column('length_mm', sa.Numeric(precision=10, scale=2), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['job_id'], ['production_jobs.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('job_id', 'log_id'),
    sa.UniqueConstraint('token')
    )
    op.create_index('ix_production_labels_job_order', 'production_labels', ['job_id', 'assembly_order'], unique=False)
    op.create_index(op.f('ix_production_labels_organization_id'), 'production_labels', ['organization_id'], unique=False)
    op.create_table('production_loads',
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('organization_id', sa.UUID(), nullable=False),
    sa.Column('job_id', sa.UUID(), nullable=False),
    sa.Column('load_no', sa.Integer(), nullable=False),
    sa.Column('bundle_numbers', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('logs_count', sa.Integer(), nullable=False),
    sa.Column('max_length_mm', sa.Numeric(precision=10, scale=2), nullable=False),
    sa.Column('volume_m3', sa.Numeric(precision=12, scale=6), nullable=False),
    sa.Column('weight_kg', sa.Numeric(precision=12, scale=3), nullable=True),
    sa.Column('over_limit', sa.Boolean(), server_default='false', nullable=False),
    sa.Column('limits', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('shipment_id', sa.UUID(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['job_id'], ['production_jobs.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['shipment_id'], ['shipments.id'], ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('job_id', 'load_no')
    )
    op.create_index(op.f('ix_production_loads_organization_id'), 'production_loads', ['organization_id'], unique=False)
    op.create_table('production_steps',
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('job_id', sa.UUID(), nullable=False),
    sa.Column('organization_id', sa.UUID(), nullable=False),
    sa.Column('kind', sa.String(length=20), nullable=False),
    sa.Column('seq', sa.Integer(), nullable=False),
    sa.Column('status', sa.String(length=20), server_default='pending', nullable=False),
    sa.Column('machine_profile_id', sa.UUID(), nullable=True),
    sa.Column('queue_position', sa.Integer(), nullable=True),
    sa.Column('estimated_minutes', sa.Integer(), nullable=True),
    sa.Column('estimate_basis', sa.String(length=20), server_default='simulated', nullable=False),
    sa.Column('started_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('finished_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('started_by', sa.UUID(), nullable=True),
    sa.Column('finished_by', sa.UUID(), nullable=True),
    sa.Column('skip_reason', sa.Text(), nullable=True),
    sa.CheckConstraint("kind in ('cutting','planing','machining','quality','packing','loading')", name='ck_production_steps_kind'),
    sa.CheckConstraint("status in ('pending','in_progress','done','skipped')", name='ck_production_steps_status'),
    sa.ForeignKeyConstraint(['finished_by'], ['users.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['job_id'], ['production_jobs.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['machine_profile_id'], ['machine_profiles.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['started_by'], ['users.id'], ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('job_id', 'kind')
    )
    op.create_index(op.f('ix_production_steps_organization_id'), 'production_steps', ['organization_id'], unique=False)
    op.create_index('ix_production_steps_queue', 'production_steps', ['machine_profile_id', 'queue_position'], unique=False)
    op.create_table('claim_events',
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('claim_id', sa.UUID(), nullable=False),
    sa.Column('from_status', sa.String(length=20), nullable=True),
    sa.Column('to_status', sa.String(length=20), nullable=False),
    sa.Column('note', sa.Text(), nullable=True),
    sa.Column('user_id', sa.UUID(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['claim_id'], ['claims.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_claim_events_claim', 'claim_events', ['claim_id', 'created_at'], unique=False)
    op.create_table('production_scans',
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('job_id', sa.UUID(), nullable=False),
    sa.Column('organization_id', sa.UUID(), nullable=False),
    sa.Column('label_id', sa.UUID(), nullable=False),
    sa.Column('step_kind', sa.String(length=20), nullable=False),
    sa.Column('user_id', sa.UUID(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['job_id'], ['production_jobs.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['label_id'], ['production_labels.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('label_id', 'step_kind')
    )
    op.create_index('ix_production_scans_job', 'production_scans', ['job_id', 'step_kind'], unique=False)
    op.create_index(op.f('ix_production_scans_organization_id'), 'production_scans', ['organization_id'], unique=False)
    op.create_table('quality_inspections',
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('organization_id', sa.UUID(), nullable=False),
    sa.Column('job_id', sa.UUID(), nullable=False),
    sa.Column('step_kind', sa.String(length=20), nullable=False),
    sa.Column('label_id', sa.UUID(), nullable=True),
    sa.Column('status', sa.String(length=20), nullable=False),
    sa.Column('items', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('note', sa.Text(), nullable=True),
    sa.Column('inspector_id', sa.UUID(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("status in ('passed','failed','tolerance_missing','incomplete')", name='ck_quality_inspections_status'),
    sa.ForeignKeyConstraint(['inspector_id'], ['users.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['job_id'], ['production_jobs.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['label_id'], ['production_labels.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_quality_inspections_job', 'quality_inspections', ['job_id', 'created_at'], unique=False)
    op.create_index(op.f('ix_quality_inspections_organization_id'), 'quality_inspections', ['organization_id'], unique=False)
    op.create_table('quality_deviations',
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('organization_id', sa.UUID(), nullable=False),
    sa.Column('job_id', sa.UUID(), nullable=False),
    sa.Column('step_kind', sa.String(length=20), nullable=False),
    sa.Column('label_id', sa.UUID(), nullable=True),
    sa.Column('inspection_id', sa.UUID(), nullable=True),
    sa.Column('description', sa.Text(), nullable=False),
    sa.Column('severity', sa.String(length=10), nullable=False),
    sa.Column('status', sa.String(length=10), server_default='open', nullable=False),
    sa.Column('disposition_note', sa.Text(), nullable=True),
    sa.Column('resolution_note', sa.Text(), nullable=True),
    sa.Column('reported_by', sa.UUID(), nullable=True),
    sa.Column('decided_by', sa.UUID(), nullable=True),
    sa.Column('resolved_by', sa.UUID(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=True),
    sa.CheckConstraint("severity in ('minor','major','critical')", name='ck_quality_deviations_severity'),
    sa.CheckConstraint("status in ('open','rework','rejected','resolved')", name='ck_quality_deviations_status'),
    sa.ForeignKeyConstraint(['decided_by'], ['users.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['inspection_id'], ['quality_inspections.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['job_id'], ['production_jobs.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['label_id'], ['production_labels.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['reported_by'], ['users.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['resolved_by'], ['users.id'], ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_quality_deviations_job', 'quality_deviations', ['job_id', 'status'], unique=False)
    op.create_index(op.f('ix_quality_deviations_organization_id'), 'quality_deviations', ['organization_id'], unique=False)


def downgrade() -> None:
    op.drop_index(op.f('ix_quality_deviations_organization_id'), table_name='quality_deviations')
    op.drop_index('ix_quality_deviations_job', table_name='quality_deviations')
    op.drop_table('quality_deviations')
    op.drop_index(op.f('ix_quality_inspections_organization_id'), table_name='quality_inspections')
    op.drop_index('ix_quality_inspections_job', table_name='quality_inspections')
    op.drop_table('quality_inspections')
    op.drop_index(op.f('ix_production_scans_organization_id'), table_name='production_scans')
    op.drop_index('ix_production_scans_job', table_name='production_scans')
    op.drop_table('production_scans')
    op.drop_index('ix_claim_events_claim', table_name='claim_events')
    op.drop_table('claim_events')
    op.drop_index('ix_production_steps_queue', table_name='production_steps')
    op.drop_index(op.f('ix_production_steps_organization_id'), table_name='production_steps')
    op.drop_table('production_steps')
    op.drop_index(op.f('ix_production_loads_organization_id'), table_name='production_loads')
    op.drop_table('production_loads')
    op.drop_index(op.f('ix_production_labels_organization_id'), table_name='production_labels')
    op.drop_index('ix_production_labels_job_order', table_name='production_labels')
    op.drop_table('production_labels')
    op.drop_index(op.f('ix_production_events_organization_id'), table_name='production_events')
    op.drop_index('ix_production_events_job', table_name='production_events')
    op.drop_table('production_events')
    op.drop_index(op.f('ix_inventory_reservations_organization_id'), table_name='inventory_reservations')
    op.drop_index(op.f('ix_inventory_reservations_item_id'), table_name='inventory_reservations')
    op.drop_table('inventory_reservations')
    op.drop_index('uq_inventory_movements_idem', table_name='inventory_movements', postgresql_where=sa.text('idempotency_key is not null'))
    op.drop_index(op.f('ix_inventory_movements_organization_id'), table_name='inventory_movements')
    op.drop_index('ix_inventory_movements_org', table_name='inventory_movements')
    op.drop_index('ix_inventory_movements_item', table_name='inventory_movements')
    op.drop_table('inventory_movements')
    op.drop_index(op.f('ix_claims_organization_id'), table_name='claims')
    op.drop_index('ix_claims_org_status', table_name='claims')
    op.drop_index(op.f('ix_claims_order_id'), table_name='claims')
    op.drop_index('ix_claims_customer', table_name='claims')
    op.drop_table('claims')
    op.drop_index('uq_production_jobs_order_active', table_name='production_jobs', postgresql_where=sa.text("status <> 'cancelled'"))
    op.drop_index(op.f('ix_production_jobs_project_id'), table_name='production_jobs')
    op.drop_index(op.f('ix_production_jobs_organization_id'), table_name='production_jobs')
    op.drop_index('ix_production_jobs_org_status', table_name='production_jobs')
    op.drop_index(op.f('ix_production_jobs_order_id'), table_name='production_jobs')
    op.drop_table('production_jobs')
    op.drop_index('ix_production_validations_project', table_name='production_validations')
    op.drop_index(op.f('ix_production_validations_organization_id'), table_name='production_validations')
    op.drop_table('production_validations')
    op.drop_index('ix_design_approvals_project', table_name='design_approvals')
    op.drop_index(op.f('ix_design_approvals_organization_id'), table_name='design_approvals')
    op.drop_table('design_approvals')
    op.drop_index(op.f('ix_machine_profiles_organization_id'), table_name='machine_profiles')
    op.drop_table('machine_profiles')
    op.drop_index(op.f('ix_inventory_items_organization_id'), table_name='inventory_items')
    op.drop_index('ix_inventory_items_lookup', table_name='inventory_items')
    op.drop_table('inventory_items')
    op.execute("DELETE FROM memberships WHERE role = 'production'")
    op.execute("DELETE FROM portal_invitations WHERE purpose = 'production'")
    _swap_check('portal_invitations', 'ck_portal_invitations_purpose', "purpose in ('customer','reseller')")
    _swap_check('memberships', 'ck_memberships_role', "role in ('owner','designer','viewer','customer')")
