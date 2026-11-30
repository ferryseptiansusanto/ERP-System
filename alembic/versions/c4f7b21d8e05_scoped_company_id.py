"""Add company_id to branch-scoped operational tables.

Every operational document now carries ``company_id`` alongside ``branch_id``
so query scoping needs no join, and a composite foreign key guarantees the
branch belongs to that company.

Revision ID: c4f7b21d8e05
Revises: a6c21e90bd34
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "c4f7b21d8e05"
down_revision: Union[str, Sequence[str], None] = "a6c21e90bd34"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


# Tables that inherit model.models.BranchScopedMixin.
SCOPED_TABLES = (
    "customer_invoices",
    "delivery_orders",
    "goods_receipts",
    "journal_entries",
    "purchase_orders",
    "purchase_requests",
    "quotations",
    "sales_orders",
    "stock_moves",
    "stock_opnames",
    "vendor_bills",
)


def upgrade() -> None:
    for table in SCOPED_TABLES:
        op.add_column(
            table,
            sa.Column("company_id", postgresql.UUID(as_uuid=True), nullable=True),
        )
        op.create_index(
            f"ix_{table}_company_id", table, ["company_id"], unique=False
        )
        op.create_foreign_key(
            f"fk_{table}_company_id_companies",
            table,
            "companies",
            ["company_id"],
            ["id"],
            ondelete="RESTRICT",
        )
        op.create_foreign_key(
            "fk_branch_scoped_branch_company",
            table,
            "branches",
            ["branch_id", "company_id"],
            ["id", "company_id"],
        )
        # Backfill existing rows from their current branch, so pre-existing
        # documents stay visible after scoping is switched on.
        op.execute(
            sa.text(
                f"""
                UPDATE {table} AS t
                SET company_id = b.company_id
                FROM branches AS b
                WHERE t.branch_id = b.id
                  AND t.company_id IS NULL
                """
            )
        )


def downgrade() -> None:
    for table in reversed(SCOPED_TABLES):
        op.drop_constraint(
            "fk_branch_scoped_branch_company", table, type_="foreignkey"
        )
        op.drop_constraint(
            f"fk_{table}_company_id_companies", table, type_="foreignkey"
        )
        op.drop_index(f"ix_{table}_company_id", table_name=table)
        op.drop_column(table, "company_id")
