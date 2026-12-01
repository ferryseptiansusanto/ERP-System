"""Create branch and user access tables missing from the baseline.

The baseline migration chain never created ``branches``,
``user_company_access``, ``user_branch_access``, nor the ``branch_id``
columns, because those models were added after the migrations were
generated. Every later migration (``a6c21e90bd34`` and ``c4f7b21d8e05``)
assumed they already existed, so ``alembic upgrade head`` previously failed
and the application could not query ``users`` at all.

This revision fills that gap so the chain applies cleanly.

Revision ID: b2d5a71f9c38
Revises: b8ad897aea84
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "b2d5a71f9c38"
down_revision: Union[str, Sequence[str], None] = "b8ad897aea84"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


# Operational tables that inherit model.models.BranchScopedMixin.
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
    op.create_table(
        "branches",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "is_active", sa.Boolean(), nullable=False, server_default=sa.true()
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column("created_by_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("company_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("code", sa.String(length=20), nullable=False),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.ForeignKeyConstraint(
            ["company_id"], ["companies.id"], ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["created_by_id"],
            ["users.id"],
            name="fk_branches_created_by_id",
            ondelete="SET NULL",
            use_alter=True,
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("company_id", "code", name="uq_branch_company_code"),
        sa.UniqueConstraint("id", "company_id", name="uq_branch_id_company"),
    )

    # Warehouses may belong to a branch; the pair must match the company.
    op.add_column(
        "warehouses",
        sa.Column("branch_id", postgresql.UUID(as_uuid=True), nullable=True),
    )
    op.create_foreign_key(
        "fk_warehouse_branch_company",
        "warehouses",
        "branches",
        ["branch_id", "company_id"],
        ["id", "company_id"],
    )

    # Document numbering is per branch, not global per document type.
    op.add_column(
        "document_sequences",
        sa.Column("branch_id", postgresql.UUID(as_uuid=True), nullable=False),
    )
    op.drop_constraint(
        "document_sequences_doc_type_key", "document_sequences", type_="unique"
    )
    op.create_foreign_key(
        "fk_document_sequences_branch_id",
        "document_sequences",
        "branches",
        ["branch_id"],
        ["id"],
        ondelete="CASCADE",
    )
    op.create_unique_constraint(
        "uq_sequence_branch_type", "document_sequences", ["branch_id", "doc_type"]
    )

    # Chart of accounts: NULL company_id marks a shared template account.
    op.add_column(
        "chart_of_accounts",
        sa.Column("company_id", postgresql.UUID(as_uuid=True), nullable=True),
    )
    op.create_foreign_key(
        "chart_of_accounts_company_id_fkey",
        "chart_of_accounts",
        "companies",
        ["company_id"],
        ["id"],
        ondelete="CASCADE",
    )
    op.drop_constraint(
        "chart_of_accounts_code_key", "chart_of_accounts", type_="unique"
    )
    op.create_unique_constraint(
        "uq_coa_company_code", "chart_of_accounts", ["company_id", "code"]
    )

    op.create_table(
        "user_company_access",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("company_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "is_default", sa.Boolean(), nullable=False, server_default=sa.false()
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["company_id"], ["companies.id"], ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "user_id", "company_id", name="uq_user_company_access"
        ),
    )
    op.create_table(
        "user_branch_access",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("branch_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "is_default", sa.Boolean(), nullable=False, server_default=sa.false()
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["branch_id"], ["branches.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", "branch_id", name="uq_user_branch_access"),
    )

    for table in SCOPED_TABLES:
        op.add_column(
            table,
            sa.Column("branch_id", postgresql.UUID(as_uuid=True), nullable=True),
        )
        op.create_index(f"ix_{table}_branch_id", table, ["branch_id"], unique=False)


def downgrade() -> None:
    for table in reversed(SCOPED_TABLES):
        op.drop_index(f"ix_{table}_branch_id", table_name=table)
        op.drop_column(table, "branch_id")

    op.drop_table("user_branch_access")
    op.drop_table("user_company_access")

    op.drop_constraint("uq_coa_company_code", "chart_of_accounts", type_="unique")
    op.create_unique_constraint(
        "chart_of_accounts_code_key", "chart_of_accounts", ["code"]
    )
    op.drop_constraint(
        "chart_of_accounts_company_id_fkey",
        "chart_of_accounts",
        type_="foreignkey",
    )
    op.drop_column("chart_of_accounts", "company_id")

    op.drop_constraint("uq_sequence_branch_type", "document_sequences", type_="unique")
    op.drop_constraint(
        "fk_document_sequences_branch_id",
        "document_sequences",
        type_="foreignkey",
    )
    op.create_unique_constraint(
        "document_sequences_doc_type_key", "document_sequences", ["doc_type"]
    )
    op.drop_column("document_sequences", "branch_id")

    op.drop_constraint("fk_warehouse_branch_company", "warehouses", type_="foreignkey")
    op.drop_column("warehouses", "branch_id")

    op.drop_table("branches")
