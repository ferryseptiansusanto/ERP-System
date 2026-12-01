"""inventory_tables

Revision ID: bb72c5290238
Revises: 0fef682f46ab
Create Date: 2026-11-28 11:40:19.230825

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'bb72c5290238'
down_revision: Union[str, Sequence[str], None] = '0fef682f46ab'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table('stock_moves',
    sa.Column('code', sa.String(length=30), nullable=False),
    sa.Column('move_type', sa.Enum('IN', 'OUT', 'TRANSFER', 'ADJUSTMENT', name='stockmovetype'), nullable=False),
    sa.Column('warehouse_id', sa.Integer(), nullable=False),
    sa.Column('destination_warehouse_id', sa.Integer(), nullable=True),
    sa.Column('reference', sa.String(length=100), nullable=True),
    sa.Column('note', sa.Text(), nullable=True),
    sa.Column('status', sa.Enum('DRAFT', 'SUBMITTED', 'APPROVED', 'PARTIAL', 'DONE', 'CANCELLED', name='documentstatus'), nullable=False),
    sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
    sa.Column('is_active', sa.Boolean(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('created_by_id', sa.Integer(), nullable=True),
    sa.ForeignKeyConstraint(['destination_warehouse_id'], ['warehouses.id'], ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['warehouse_id'], ['warehouses.id'], ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('code')
    )
    op.create_table('stock_opnames',
    sa.Column('code', sa.String(length=30), nullable=False),
    sa.Column('warehouse_id', sa.Integer(), nullable=False),
    sa.Column('opname_date', sa.Date(), nullable=False),
    sa.Column('status', sa.Enum('DRAFT', 'SUBMITTED', 'APPROVED', 'PARTIAL', 'DONE', 'CANCELLED', name='documentstatus'), nullable=False),
    sa.Column('note', sa.Text(), nullable=True),
    sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
    sa.Column('is_active', sa.Boolean(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('created_by_id', sa.Integer(), nullable=True),
    sa.ForeignKeyConstraint(['warehouse_id'], ['warehouses.id'], ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('code')
    )
    op.create_table('stock_move_lines',
    sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
    sa.Column('stock_move_id', sa.Integer(), nullable=False),
    sa.Column('product_id', sa.Integer(), nullable=False),
    sa.Column('quantity', sa.Numeric(precision=18, scale=4), nullable=False),
    sa.ForeignKeyConstraint(['product_id'], ['products.id'], ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['stock_move_id'], ['stock_moves.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_table('stock_opname_lines',
    sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
    sa.Column('stock_opname_id', sa.Integer(), nullable=False),
    sa.Column('product_id', sa.Integer(), nullable=False),
    sa.Column('system_quantity', sa.Numeric(precision=18, scale=4), nullable=False),
    sa.Column('actual_quantity', sa.Numeric(precision=18, scale=4), nullable=False),
    sa.ForeignKeyConstraint(['product_id'], ['products.id'], ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['stock_opname_id'], ['stock_opnames.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )

    # Audit `created_by_id` foreign keys are created separately to resolve the
    # circular dependency introduced by the AuditMixin.
    op.create_foreign_key(
        'fk_stock_moves_created_by_id', 'stock_moves', 'users',
        ['created_by_id'], ['id'], ondelete='SET NULL',
    )
    op.create_foreign_key(
        'fk_stock_opnames_created_by_id', 'stock_opnames', 'users',
        ['created_by_id'], ['id'], ondelete='SET NULL',
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_constraint(
        'fk_stock_moves_created_by_id', 'stock_moves', type_='foreignkey'
    )
    op.drop_constraint(
        'fk_stock_opnames_created_by_id', 'stock_opnames', type_='foreignkey'
    )

    op.drop_table('stock_opname_lines')
    op.drop_table('stock_move_lines')
    op.drop_table('stock_opnames')
    op.drop_table('stock_moves')

    op.execute('DROP TYPE IF EXISTS documentstatus')
    op.execute('DROP TYPE IF EXISTS stockmovetype')
