"""accounting_tables

Revision ID: b8ad897aea84
Revises: ad3c630f2d37
Create Date: 2026-11-28 12:28:20.954502

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


# revision identifiers, used by Alembic.
revision: str = 'b8ad897aea84'
down_revision: Union[str, Sequence[str], None] = 'ad3c630f2d37'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


DOCUMENT_STATUS = postgresql.ENUM(
    'DRAFT', 'SUBMITTED', 'APPROVED', 'PARTIAL', 'DONE', 'CANCELLED',
    name='documentstatus',
    create_type=False,
)


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table('journal_entries',
    sa.Column('code', sa.String(length=30), nullable=False),
    sa.Column('entry_date', sa.Date(), nullable=False),
    sa.Column('status', DOCUMENT_STATUS, nullable=False),
    sa.Column('note', sa.Text(), nullable=True),
    sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
    sa.Column('is_active', sa.Boolean(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('created_by_id', sa.Integer(), nullable=True),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('code')
    )
    op.create_table('journal_entry_lines',
    sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
    sa.Column('journal_entry_id', sa.Integer(), nullable=False),
    sa.Column('account_id', sa.Integer(), nullable=False),
    sa.Column('debit', sa.Numeric(precision=18, scale=4), nullable=False),
    sa.Column('credit', sa.Numeric(precision=18, scale=4), nullable=False),
    sa.ForeignKeyConstraint(['account_id'], ['chart_of_accounts.id'], ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['journal_entry_id'], ['journal_entries.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )

    # Audit `created_by_id` foreign keys are created separately to resolve the
    # circular dependency introduced by the AuditMixin.
    op.create_foreign_key(
        'fk_journal_entries_created_by_id', 'journal_entries', 'users',
        ['created_by_id'], ['id'], ondelete='SET NULL',
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_constraint(
        'fk_journal_entries_created_by_id', 'journal_entries', type_='foreignkey'
    )

    op.drop_table('journal_entry_lines')
    op.drop_table('journal_entries')
