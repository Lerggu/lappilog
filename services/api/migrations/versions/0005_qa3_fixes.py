"""QA-korjaukset (BUG-023/024/025/030, SEC-035): asiakasrajaus, tilauksen huomautukset, tarjouspyynnön uniikkius.

- quotations.customer_org_id, orders.customer_org_id, project_comments.customer_org_id (asiakasorganisaatiorajaus)
- orders.notes -> customer_notes + orders.internal_notes
- users.email_verified (kutsulla luodut tilit false)
- quote_requests: indeksi quotation_id (BUG-030) + osittainen uniikki avoimille pyynnöille (BUG-025)

Täyttö olemassa oleville riveille on paras arvaus: tarjous -> tarjouspyynnön pyytäjä, muuten projektin vanhin aktiivinen
jako; tilaus -> tarjouksen asiakas; asiakkaan kommentti -> kirjoittajaorganisaatio; henkilökunnan kommentti -> projektin
ainoa aktiivinen jako (usean jaon projektilla NULL = näkyy vain henkilökunnalle). Downgrade poistaa lisäykset
(internal_notes-sisältö menetetään, customer_notes -> notes).

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-13
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = '0005'
down_revision: Union[str, None] = '0004'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # --- BUG-023: asiakasorganisaatiorajaus
    op.add_column('quotations', sa.Column('customer_org_id', sa.UUID(), nullable=True))
    op.create_foreign_key('quotations_customer_org_id_fkey', 'quotations', 'organizations', ['customer_org_id'], ['id'],
                          ondelete='SET NULL')
    op.create_index('ix_quotations_customer_org_id', 'quotations', ['customer_org_id'], unique=False)
    op.add_column('orders', sa.Column('customer_org_id', sa.UUID(), nullable=True))
    op.create_foreign_key('orders_customer_org_id_fkey', 'orders', 'organizations', ['customer_org_id'], ['id'],
                          ondelete='SET NULL')
    op.create_index('ix_orders_customer_org', 'orders', ['customer_org_id', 'created_at'], unique=False)
    op.add_column('project_comments', sa.Column('customer_org_id', sa.UUID(), nullable=True))
    op.create_foreign_key('project_comments_customer_org_id_fkey', 'project_comments', 'organizations',
                          ['customer_org_id'], ['id'], ondelete='SET NULL')
    op.create_index('ix_project_comments_thread', 'project_comments', ['project_id', 'customer_org_id', 'created_at'],
                    unique=False)
    # täyttö (paras arvaus)
    op.execute("""
        UPDATE quotations q SET customer_org_id = qr.requester_org_id
        FROM (SELECT DISTINCT ON (quotation_id) quotation_id, requester_org_id FROM quote_requests
              WHERE quotation_id IS NOT NULL ORDER BY quotation_id, created_at DESC) qr
        WHERE qr.quotation_id = q.id AND q.customer_org_id IS NULL""")
    op.execute("""
        UPDATE quotations q SET customer_org_id = s.customer_org_id
        FROM (SELECT DISTINCT ON (project_id) project_id, customer_org_id FROM project_shares
              WHERE revoked_at IS NULL ORDER BY project_id, created_at, id) s
        WHERE s.project_id = q.project_id AND q.customer_org_id IS NULL""")
    op.execute("""
        UPDATE orders o SET customer_org_id = q.customer_org_id
        FROM quotations q WHERE q.id = o.quotation_id AND o.customer_org_id IS NULL""")
    op.execute("""
        UPDATE orders o SET customer_org_id = qr.requester_org_id
        FROM quote_requests qr WHERE qr.id = o.quote_request_id AND o.customer_org_id IS NULL""")
    op.execute("UPDATE project_comments SET customer_org_id = author_org_id WHERE author_kind = 'customer'")
    op.execute("""
        UPDATE project_comments c SET customer_org_id = s.customer_org_id
        FROM (SELECT project_id, min(customer_org_id::text)::uuid AS customer_org_id FROM project_shares
              WHERE revoked_at IS NULL GROUP BY project_id HAVING count(*) = 1) s
        WHERE s.project_id = c.project_id AND c.author_kind = 'staff' AND c.customer_org_id IS NULL""")

    # --- BUG-024: tilauksen huomautukset
    op.alter_column('orders', 'notes', new_column_name='customer_notes')
    op.add_column('orders', sa.Column('internal_notes', sa.Text(), nullable=True))

    # --- SEC-035: sähköpostin varmennustila (olemassa olevat tilit katsotaan varmennetuiksi)
    op.add_column('users', sa.Column('email_verified', sa.Boolean(), server_default='true', nullable=False))

    # --- BUG-030 / BUG-025
    op.create_index('ix_quote_requests_quotation_id', 'quote_requests', ['quotation_id'], unique=False)
    op.execute("""
        UPDATE quote_requests SET status = 'closed', closed_reason = 'other', closed_at = now()
        WHERE id IN (SELECT id FROM (
            SELECT id, row_number() OVER (PARTITION BY requester_org_id, organization_id, source_project_id
                                          ORDER BY created_at, id) AS rn
            FROM quote_requests WHERE status <> 'closed' AND source_project_id IS NOT NULL) d WHERE d.rn > 1)""")
    op.create_index('uq_quote_requests_open', 'quote_requests',
                    ['requester_org_id', 'organization_id', 'source_project_id'], unique=True,
                    postgresql_where=sa.text("status <> 'closed' and source_project_id is not null"))


def downgrade() -> None:
    op.drop_index('uq_quote_requests_open', table_name='quote_requests',
                  postgresql_where=sa.text("status <> 'closed' and source_project_id is not null"))
    op.drop_index('ix_quote_requests_quotation_id', table_name='quote_requests')
    op.drop_column('users', 'email_verified')
    op.drop_column('orders', 'internal_notes')
    op.alter_column('orders', 'customer_notes', new_column_name='notes')
    op.drop_index('ix_project_comments_thread', table_name='project_comments')
    op.drop_constraint('project_comments_customer_org_id_fkey', 'project_comments', type_='foreignkey')
    op.drop_column('project_comments', 'customer_org_id')
    op.drop_index('ix_orders_customer_org', table_name='orders')
    op.drop_constraint('orders_customer_org_id_fkey', 'orders', type_='foreignkey')
    op.drop_column('orders', 'customer_org_id')
    op.drop_index('ix_quotations_customer_org_id', table_name='quotations')
    op.drop_constraint('quotations_customer_org_id_fkey', 'quotations', type_='foreignkey')
    op.drop_column('quotations', 'customer_org_id')
