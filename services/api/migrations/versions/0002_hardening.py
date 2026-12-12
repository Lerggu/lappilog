"""Kovennus (T-010): organisaation laji AI-kanavaa varten (SEC-005) ja vanhentunut-tila tarjous- ja
tilausluonnoksille (BUG-008: suunnitelman muutos mitätöi luonnoksen hyväksyttävyyden).

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-12
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = '0002'
down_revision: Union[str, None] = '0001'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('organizations', sa.Column('kind', sa.String(length=20), server_default='customer', nullable=False))
    op.create_check_constraint('ck_organizations_kind', 'organizations', "kind in ('manufacturer','customer')")
    op.drop_constraint('ck_purchase_orders_status', 'purchase_orders', type_='check')
    op.create_check_constraint('ck_purchase_orders_status', 'purchase_orders', "status in ('draft','stale','approved')")
    op.drop_constraint('ck_quotations_status', 'quotations', type_='check')
    op.create_check_constraint('ck_quotations_status', 'quotations',
                               "status in ('draft','stale','sent','accepted','rejected')")


def downgrade() -> None:
    # Vanhentuneet luonnokset palautetaan draft-tilaan (vanha skeema ei tunne 'stale'-tilaa).
    op.execute("UPDATE purchase_orders SET status = 'draft' WHERE status = 'stale'")
    op.execute("UPDATE quotations SET status = 'draft' WHERE status = 'stale'")
    op.drop_constraint('ck_quotations_status', 'quotations', type_='check')
    op.create_check_constraint('ck_quotations_status', 'quotations', "status in ('draft','sent','accepted','rejected')")
    op.drop_constraint('ck_purchase_orders_status', 'purchase_orders', type_='check')
    op.create_check_constraint('ck_purchase_orders_status', 'purchase_orders', "status in ('draft','approved')")
    op.drop_constraint('ck_organizations_kind', 'organizations', type_='check')
    op.drop_column('organizations', 'kind')
