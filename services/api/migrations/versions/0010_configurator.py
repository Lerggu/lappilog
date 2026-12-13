"""Kuluttajakonfiguraattori (docs/CONFIGURATOR.md).

- `org_configurator_settings`: käyttöönotto, `configurator_show_prices` (oletus true), lisäorigin-osoitteet.
- `configurator_shares`: jaettavat konfiguraatiolinkit (vain koodin SHA-256-tiiviste, ei henkilötietoja).
- `embed_sessions`: `kind` (embed | configurator), `config`, `config_history`.
- `embed_leads`: `source`, `desired_delivery_month`, `site_municipality`, `configuration`, `price_estimate`.
Downgrade poistaa uudet sarakkeet ja taulut (konfiguraattoridata menetetään).

Revision ID: 0010
Revises: 0009
Create Date: 2026-12-13
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = '0010'
down_revision: Union[str, None] = '0009'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table('org_configurator_settings',
    sa.Column('organization_id', sa.UUID(), nullable=False),
    sa.Column('enabled', sa.Boolean(), server_default='false', nullable=False),
    sa.Column('configurator_show_prices', sa.Boolean(), server_default='true', nullable=False),
    sa.Column('allowed_origins', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('organization_id')
    )
    op.add_column('embed_sessions', sa.Column('kind', sa.String(length=20), server_default='embed', nullable=False))
    op.add_column('embed_sessions', sa.Column('config', postgresql.JSONB(astext_type=sa.Text()), nullable=True))
    op.add_column('embed_sessions', sa.Column('config_history', postgresql.JSONB(astext_type=sa.Text()), nullable=True))
    op.create_check_constraint('ck_embed_sessions_kind', 'embed_sessions', "kind in ('embed','configurator')")
    op.add_column('embed_leads', sa.Column('source', sa.String(length=20), server_default='embed', nullable=False))
    op.add_column('embed_leads', sa.Column('desired_delivery_month', sa.String(length=7), nullable=True))
    op.add_column('embed_leads', sa.Column('site_municipality', sa.String(length=120), nullable=True))
    op.add_column('embed_leads', sa.Column('configuration', postgresql.JSONB(astext_type=sa.Text()), nullable=True))
    op.add_column('embed_leads', sa.Column('price_estimate', postgresql.JSONB(astext_type=sa.Text()), nullable=True))
    op.create_check_constraint('ck_embed_leads_source', 'embed_leads', "source in ('embed','configurator')")
    op.create_table('configurator_shares',
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('organization_id', sa.UUID(), nullable=False),
    sa.Column('session_id', sa.UUID(), nullable=True),
    sa.Column('code_hash', sa.String(length=64), nullable=False),
    sa.Column('config', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['session_id'], ['embed_sessions.id'], ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('code_hash')
    )
    op.create_index(op.f('ix_configurator_shares_organization_id'), 'configurator_shares', ['organization_id'], unique=False)
    op.create_index(op.f('ix_configurator_shares_session_id'), 'configurator_shares', ['session_id'], unique=False)
    op.create_index('ix_configurator_shares_org_created', 'configurator_shares', ['organization_id', 'created_at'], unique=False)
    op.create_index('ix_configurator_shares_expires', 'configurator_shares', ['expires_at'], unique=False)
    # kiintiölaskennat: sessiot per organisaatio/laji/päivä
    op.create_index('ix_embed_sessions_org_kind_created', 'embed_sessions', ['organization_id', 'kind', 'created_at'], unique=False)


def downgrade() -> None:
    op.drop_index('ix_embed_sessions_org_kind_created', table_name='embed_sessions')
    op.drop_index('ix_configurator_shares_expires', table_name='configurator_shares')
    op.drop_index('ix_configurator_shares_org_created', table_name='configurator_shares')
    op.drop_index(op.f('ix_configurator_shares_session_id'), table_name='configurator_shares')
    op.drop_index(op.f('ix_configurator_shares_organization_id'), table_name='configurator_shares')
    op.drop_table('configurator_shares')
    op.drop_constraint('ck_embed_leads_source', 'embed_leads', type_='check')
    for c in ('price_estimate', 'configuration', 'site_municipality', 'desired_delivery_month', 'source'):
        op.drop_column('embed_leads', c)
    op.drop_constraint('ck_embed_sessions_kind', 'embed_sessions', type_='check')
    for c in ('config_history', 'config', 'kind'):
        op.drop_column('embed_sessions', c)
    op.drop_table('org_configurator_settings')
