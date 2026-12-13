"""Vaihe 5: kansainvälistyminen (kielet, maaprofiilit, white label, upotettu suunnittelija, markkinapaikan perusta).

Muutokset: users.language (null = automaattinen); organizations.language/country/display_currency/slug/custom_domain/
custom_domain_verified; projects.country/source. Uudet taulut: org_branding, org_embed_settings, embed_sessions,
embed_leads, manufacturer_profiles, marketplace_referrals. Oletukset: kieli fi, maa FI (vastaa vaiheiden 1-4 oletusta,
joten olemassa oleva data ei muutu). Downgrade pudottaa uudet taulut ja sarakkeet (upotussessiot, liidit,
brändäys ja markkinapaikkakirjaukset menetetään; upotusprojektit `source = 'embed'` poistetaan).

Revision ID: 0008
Revises: 0007
Create Date: 2026-12-13
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = '0008'
down_revision: Union[str, None] = '0007'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # --- käyttäjä
    op.add_column('users', sa.Column('language', sa.String(length=5), nullable=True))
    op.create_check_constraint('ck_users_language', 'users', "language is null or language in ('fi','sv','en','de')")
    # --- organisaatio
    op.add_column('organizations', sa.Column('language', sa.String(length=5), server_default='fi', nullable=False))
    op.add_column('organizations', sa.Column('country', sa.String(length=2), server_default='FI', nullable=False))
    op.add_column('organizations', sa.Column('display_currency', sa.String(length=3), nullable=True))
    op.add_column('organizations', sa.Column('slug', sa.String(length=63), nullable=True))
    op.add_column('organizations', sa.Column('custom_domain', sa.String(length=253), nullable=True))
    op.add_column('organizations', sa.Column('custom_domain_verified', sa.Boolean(), server_default='false',
                                             nullable=False))
    op.create_check_constraint('ck_organizations_language', 'organizations', "language in ('fi','sv','en','de')")
    op.create_check_constraint('ck_organizations_country', 'organizations', "country ~ '^[A-Z]{2}$'")
    op.create_check_constraint('ck_organizations_display_currency', 'organizations',
                               "display_currency is null or display_currency in ('EUR','SEK','NOK')")
    op.create_check_constraint('ck_organizations_slug', 'organizations',
                               "slug is null or slug ~ '^[a-z0-9][a-z0-9-]{1,61}[a-z0-9]$'")
    op.create_index('uq_organizations_slug', 'organizations', ['slug'], unique=True,
                    postgresql_where=sa.text('slug is not null'))
    op.create_index('uq_organizations_custom_domain', 'organizations', ['custom_domain'], unique=True,
                    postgresql_where=sa.text('custom_domain is not null'))
    # --- projekti
    op.add_column('projects', sa.Column('country', sa.String(length=2), nullable=True))
    op.add_column('projects', sa.Column('source', sa.String(length=10), server_default='app', nullable=False))
    op.create_check_constraint('ck_projects_country', 'projects', "country is null or country ~ '^[A-Z]{2}$'")
    op.create_check_constraint('ck_projects_source', 'projects', "source in ('app','embed')")

    op.create_table('org_branding',
    sa.Column('organization_id', sa.UUID(), nullable=False),
    sa.Column('brand_name', sa.String(length=100), nullable=True),
    sa.Column('logo_url', sa.String(length=500), nullable=True),
    sa.Column('logo_data', sa.LargeBinary(), nullable=True),
    sa.Column('logo_content_type', sa.String(length=30), nullable=True),
    sa.Column('logo_sha256', sa.String(length=64), nullable=True),
    sa.Column('primary_color', sa.String(length=7), nullable=True),
    sa.Column('secondary_color', sa.String(length=7), nullable=True),
    sa.Column('accent_color', sa.String(length=7), nullable=True),
    sa.Column('email_signature', sa.Text(), nullable=True),
    sa.Column('published', sa.Boolean(), server_default='false', nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('organization_id')
    )
    op.create_table('org_embed_settings',
    sa.Column('organization_id', sa.UUID(), nullable=False),
    sa.Column('enabled', sa.Boolean(), server_default='false', nullable=False),
    sa.Column('allowed_origins', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('organization_id')
    )
    op.create_table('embed_sessions',
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('organization_id', sa.UUID(), nullable=False),
    sa.Column('project_id', sa.UUID(), nullable=False),
    sa.Column('token_hash', sa.String(length=64), nullable=False),
    sa.Column('origin', sa.String(length=300), nullable=False),
    sa.Column('ip_hash', sa.String(length=64), nullable=True),
    sa.Column('language', sa.String(length=5), server_default='fi', nullable=False),
    sa.Column('tool_calls', sa.Integer(), server_default='0', nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('locked_at', sa.DateTime(timezone=True), nullable=True),
    sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['project_id'], ['projects.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('token_hash')
    )
    op.create_index('ix_embed_sessions_org_created', 'embed_sessions', ['organization_id', 'created_at'], unique=False)
    op.create_index('ix_embed_sessions_expires', 'embed_sessions', ['expires_at'], unique=False)
    op.create_index(op.f('ix_embed_sessions_organization_id'), 'embed_sessions', ['organization_id'], unique=False)
    op.create_index(op.f('ix_embed_sessions_project_id'), 'embed_sessions', ['project_id'], unique=False)
    op.create_table('embed_leads',
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('organization_id', sa.UUID(), nullable=False),
    sa.Column('session_id', sa.UUID(), nullable=True),
    sa.Column('project_id', sa.UUID(), nullable=True),
    sa.Column('version', sa.Integer(), nullable=False),
    sa.Column('spec_hash', sa.String(length=64), nullable=False),
    sa.Column('contact_name', sa.String(length=200), nullable=False),
    sa.Column('contact_email', sa.String(length=320), nullable=False),
    sa.Column('contact_phone', sa.String(length=50), nullable=True),
    sa.Column('message', sa.Text(), nullable=True),
    sa.Column('country', sa.String(length=2), nullable=True),
    sa.Column('language', sa.String(length=5), server_default='fi', nullable=False),
    sa.Column('consent_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('status', sa.String(length=20), server_default='new', nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=True),
    sa.CheckConstraint("status in ('new','in_progress','closed')", name='ck_embed_leads_status'),
    sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['project_id'], ['projects.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['session_id'], ['embed_sessions.id'], ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('session_id')
    )
    op.create_index('ix_embed_leads_queue', 'embed_leads', ['organization_id', 'status', 'created_at'], unique=False)
    op.create_index(op.f('ix_embed_leads_organization_id'), 'embed_leads', ['organization_id'], unique=False)
    op.create_table('manufacturer_profiles',
    sa.Column('organization_id', sa.UUID(), nullable=False),
    sa.Column('listed', sa.Boolean(), server_default='false', nullable=False),
    sa.Column('description', sa.Text(), nullable=True),
    sa.Column('website', sa.String(length=300), nullable=True),
    sa.Column('ships_to_countries', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('languages', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('organization_id')
    )
    op.create_table('marketplace_referrals',
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('manufacturer_org_id', sa.UUID(), nullable=False),
    sa.Column('requester_org_id', sa.UUID(), nullable=True),
    sa.Column('quote_request_id', sa.UUID(), nullable=True),
    sa.Column('lead_id', sa.UUID(), nullable=True),
    sa.Column('source', sa.String(length=20), nullable=False),
    sa.Column('country', sa.String(length=2), nullable=True),
    sa.Column('commission_pct', sa.Numeric(precision=5, scale=2), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("source in ('marketplace','embed')", name='ck_marketplace_referrals_source'),
    sa.ForeignKeyConstraint(['manufacturer_org_id'], ['organizations.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['requester_org_id'], ['organizations.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['quote_request_id'], ['quote_requests.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['lead_id'], ['embed_leads.id'], ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_marketplace_referrals_mfr', 'marketplace_referrals', ['manufacturer_org_id', 'created_at'],
                    unique=False)
    # julkinen hakemisto: vain listatut valmistajat
    op.create_index('ix_manufacturer_profiles_listed', 'manufacturer_profiles', ['listed'], unique=False,
                    postgresql_where=sa.text('listed'))


def downgrade() -> None:
    op.drop_index('ix_manufacturer_profiles_listed', table_name='manufacturer_profiles')
    op.drop_table('marketplace_referrals')
    op.drop_table('manufacturer_profiles')
    op.drop_table('embed_leads')
    op.drop_table('embed_sessions')
    op.drop_table('org_embed_settings')
    op.drop_table('org_branding')
    op.execute("DELETE FROM projects WHERE source = 'embed'")
    op.drop_constraint('ck_projects_source', 'projects', type_='check')
    op.drop_constraint('ck_projects_country', 'projects', type_='check')
    op.drop_column('projects', 'source')
    op.drop_column('projects', 'country')
    op.drop_index('uq_organizations_custom_domain', table_name='organizations')
    op.drop_index('uq_organizations_slug', table_name='organizations')
    for c in ('ck_organizations_slug', 'ck_organizations_display_currency', 'ck_organizations_country',
              'ck_organizations_language'):
        op.drop_constraint(c, 'organizations', type_='check')
    for col in ('custom_domain_verified', 'custom_domain', 'slug', 'display_currency', 'country', 'language'):
        op.drop_column('organizations', col)
    op.drop_constraint('ck_users_language', 'users', type_='check')
    op.drop_column('users', 'language')
