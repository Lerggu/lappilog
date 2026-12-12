"""Vaihe 2: ammattimainen tarjous (tilakone, versiosidonta, katteet, voimassaolo).

Lisää quotations-tauluun spec_hash, revision, supersedes_id, valid_until, tarkastus-/lähetys-/päätösmetatiedot
ja laajentaa tilat (reviewed, expired, superseded). Vanhat rivit säilyvät (spec_hash luetaan data-JSONB:stä).

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-12
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = '0003'
down_revision: Union[str, None] = '0002'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_NEW = "status in ('draft','reviewed','sent','accepted','rejected','expired','stale','superseded')"
_OLD = "status in ('draft','stale','sent','accepted','rejected')"


def _user_col(name: str) -> sa.Column:
    return sa.Column(name, postgresql.UUID(as_uuid=True), nullable=True)


def upgrade() -> None:
    op.add_column('quotations', sa.Column('spec_hash', sa.String(length=64), nullable=True))
    op.add_column('quotations', sa.Column('revision', sa.Integer(), server_default='1', nullable=False))
    op.add_column('quotations', sa.Column('supersedes_id', postgresql.UUID(as_uuid=True), nullable=True))
    op.add_column('quotations', sa.Column('valid_until', sa.Date(), nullable=True))
    op.add_column('quotations', sa.Column('updated_at', sa.DateTime(timezone=True), nullable=True))
    for c in ('reviewed_by', 'sent_by', 'decided_by'):
        op.add_column('quotations', _user_col(c))
    for c in ('reviewed_at', 'sent_at', 'decided_at'):
        op.add_column('quotations', sa.Column(c, sa.DateTime(timezone=True), nullable=True))
    op.add_column('quotations', sa.Column('decision_note', sa.Text(), nullable=True))
    op.create_foreign_key('quotations_supersedes_id_fkey', 'quotations', 'quotations', ['supersedes_id'], ['id'],
                          ondelete='SET NULL')
    for c in ('reviewed_by', 'sent_by', 'decided_by'):
        op.create_foreign_key(f'quotations_{c}_fkey', 'quotations', 'users', [c], ['id'], ondelete='SET NULL')
    # vanhat rivit: sidonta luetaan JSONB:stä
    op.execute("UPDATE quotations SET spec_hash = data->>'spec_hash', "
               "valid_until = CASE WHEN data->>'valid_until' ~ '^\\d{4}-\\d{2}-\\d{2}$' "
               "THEN (data->>'valid_until')::date END")
    op.drop_constraint('ck_quotations_status', 'quotations', type_='check')
    op.create_check_constraint('ck_quotations_status', 'quotations', _NEW)


def downgrade() -> None:
    # Uudet tilat eivät kuulu vanhaan skeemaan: reviewed → draft, expired/superseded → stale.
    op.execute("UPDATE quotations SET status = 'draft' WHERE status = 'reviewed'")
    op.execute("UPDATE quotations SET status = 'stale' WHERE status in ('expired','superseded')")
    op.drop_constraint('ck_quotations_status', 'quotations', type_='check')
    op.create_check_constraint('ck_quotations_status', 'quotations', _OLD)
    for c in ('reviewed_by', 'sent_by', 'decided_by'):
        op.drop_constraint(f'quotations_{c}_fkey', 'quotations', type_='foreignkey')
    op.drop_constraint('quotations_supersedes_id_fkey', 'quotations', type_='foreignkey')
    for c in ('decision_note', 'decided_at', 'sent_at', 'reviewed_at', 'decided_by', 'sent_by', 'reviewed_by',
              'updated_at', 'valid_until', 'supersedes_id', 'revision', 'spec_hash'):
        op.drop_column('quotations', c)
