"""Vaihe 5 QA-korjaukset (docs/QA_PHASE5.md): SEC-042, SEC-043, SEC-049, BUG-052, BUG-054.

- SEC-042: `uq_organizations_custom_domain` vain vahvistetuille (`custom_domain_verified`); uusi ei-uniikki haku-
  indeksi; `custom_domain_token` (DNS TXT -haaste) ja `custom_domain_claimed_at`.
- SEC-043: `slug_reservations` (vapautuneen slugin karenssi).
- SEC-049: `embed_leads.anonymized_at`, retention-indeksi; olemassa olevat `embed_sessions.ip_hash`-arvot nollataan
  (suolaamattomat tiivisteet eivät ole enää käytössä).
- BUG-052: ulkoiset `org_branding.logo_url`-arvot nollataan (vain ladattu logo tuetaan; CSP ei salli kolmannen osapuolen kuvia).
- BUG-054: `org_embed_settings.allowed_origins` normalisoidaan (oletusportti :443/:80 pois).
- Indeksi `ix_embed_sessions_org_origin_created` origin-kohtaisille päiväkiintiöille (SEC-046).
Downgrade palauttaa skeeman; nollatut arvot (ip_hash, logo_url) eivät palaa.

Revision ID: 0009
Revises: 0008
Create Date: 2026-12-13
"""
import json
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = '0009'
down_revision: Union[str, None] = '0008'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _strip_default_port(o: str) -> str:
    for suffix in (":443", ":80"):
        scheme = "https://" if suffix == ":443" else "http://"
        if o.startswith(scheme) and o.endswith(suffix):
            return o[: -len(suffix)]
    return o


def upgrade() -> None:
    # --- SEC-042
    op.add_column('organizations', sa.Column('custom_domain_token', sa.String(length=64), nullable=True))
    op.add_column('organizations', sa.Column('custom_domain_claimed_at', sa.DateTime(timezone=True), nullable=True))
    op.drop_index('uq_organizations_custom_domain', table_name='organizations')
    op.create_index('uq_organizations_custom_domain', 'organizations', ['custom_domain'], unique=True,
                    postgresql_where=sa.text('custom_domain is not null and custom_domain_verified'))
    op.create_index('ix_organizations_custom_domain', 'organizations', ['custom_domain'], unique=False,
                    postgresql_where=sa.text('custom_domain is not null'))
    # --- SEC-043
    op.create_table('slug_reservations',
    sa.Column('slug', sa.String(length=63), nullable=False),
    sa.Column('organization_id', sa.UUID(), nullable=False),
    sa.Column('reserved_until', sa.DateTime(timezone=True), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('slug')
    )
    op.create_index(op.f('ix_slug_reservations_organization_id'), 'slug_reservations', ['organization_id'], unique=False)
    # --- SEC-049 / SEC-046
    op.add_column('embed_leads', sa.Column('anonymized_at', sa.DateTime(timezone=True), nullable=True))
    op.create_index('ix_embed_leads_retention', 'embed_leads', ['created_at'], unique=False,
                    postgresql_where=sa.text('anonymized_at is null'))
    op.create_index('ix_embed_sessions_org_origin_created', 'embed_sessions', ['organization_id', 'origin', 'created_at'],
                    unique=False)
    op.execute("UPDATE embed_sessions SET ip_hash = NULL")
    # --- BUG-052
    op.execute("UPDATE org_branding SET logo_url = NULL")
    # --- BUG-054
    conn = op.get_bind()
    rows = conn.execute(sa.text("SELECT organization_id, allowed_origins FROM org_embed_settings")).all()
    for org_id, origins in rows:
        origins = origins if isinstance(origins, list) else json.loads(origins or "[]")
        new = list(dict.fromkeys(_strip_default_port(o) for o in origins))
        if new != origins:
            conn.execute(sa.text("UPDATE org_embed_settings SET allowed_origins = CAST(:o AS jsonb) WHERE organization_id = :i"),
                         {"o": json.dumps(new), "i": org_id})


def downgrade() -> None:
    op.drop_index('ix_embed_sessions_org_origin_created', table_name='embed_sessions')
    op.drop_index('ix_embed_leads_retention', table_name='embed_leads')
    op.drop_column('embed_leads', 'anonymized_at')
    op.drop_index(op.f('ix_slug_reservations_organization_id'), table_name='slug_reservations')
    op.drop_table('slug_reservations')
    op.drop_index('ix_organizations_custom_domain', table_name='organizations')
    op.drop_index('uq_organizations_custom_domain', table_name='organizations')
    # vahvistamattomat kaksoiskappaleet estäisivät vanhan uniikin indeksin: tyhjennetään ne
    op.execute("""UPDATE organizations o SET custom_domain = NULL, custom_domain_verified = false
                  WHERE custom_domain IS NOT NULL AND NOT custom_domain_verified
                  AND EXISTS (SELECT 1 FROM organizations x WHERE x.custom_domain = o.custom_domain AND x.id <> o.id)""")
    op.create_index('uq_organizations_custom_domain', 'organizations', ['custom_domain'], unique=True,
                    postgresql_where=sa.text('custom_domain is not null'))
    op.drop_column('organizations', 'custom_domain_claimed_at')
    op.drop_column('organizations', 'custom_domain_token')
