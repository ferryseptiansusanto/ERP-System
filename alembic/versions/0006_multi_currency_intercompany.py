"""Multi-currency rates and intercompany reconciliation tables.

Tahap 5 — ``21-multi-currency.md`` and ``22-intercompany.md``. Three tables are
created in dependency order: ``exchange_rates`` (no foreign key besides the
audit author), ``intercompany_accounts`` (group + two companies + two accounts),
then ``intercompany_transactions``.

The guards mirror ``model/consolidation.py`` and ``model/intercompany.py``:

* ``uq_exchange_rate_pair_date_type`` — one rate per pair/date/purpose,
* ``ck_exchange_rate_currency_pair`` / ``ck_exchange_rate_positive`` — an
  identity rate is never stored and a rate is always positive,
* ``ck_intercompany_*_entity_pair`` — the two sides of an intercompany record can
  never be the same entity,
* ``ck_intercompany_transaction_positive_amount`` — a transaction is non-zero,
* ``uq_intercompany_account_mapping`` — one account mapping per direction.

``translationtype`` is the PostgreSQL enum of ``TranslationType``; the downgrade
drops it explicitly because dropping a table does not drop its types.

``created_by_id`` carries a deferred (``use_alter``) foreign key, which
``op.create_table`` never emits — each one is created explicitly below, exactly
like revisions ``0004`` and ``0005``.

Revision ID: 0006_multi_currency_intercompany
Revises: 0005_audit_created_by_fk
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "0006_multi_currency_intercompany"
down_revision: Union[str, Sequence[str], None] = "0005_audit_created_by_fk"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

#: Tables introduced by this revision; all inherit ``AuditMixin``.
NEW_TABLES = (
    "exchange_rates",
    "intercompany_accounts",
    "intercompany_transactions",
)


def upgrade() -> None:
    op.create_table(
        "exchange_rates",
        sa.Column("from_currency", sa.String(length=3), nullable=False),
        sa.Column("to_currency", sa.String(length=3), nullable=False),
        sa.Column("rate", sa.Numeric(precision=18, scale=6), nullable=False),
        sa.Column("rate_date", sa.Date(), nullable=False),
        sa.Column(
            "rate_type",
            sa.Enum("CLOSING", "AVERAGE", "HISTORICAL", name="translationtype"),
            nullable=False,
        ),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("created_by_id", sa.Uuid(), nullable=True),
        sa.CheckConstraint(
            "from_currency <> to_currency", name="ck_exchange_rate_currency_pair"
        ),
        sa.CheckConstraint("rate > 0", name="ck_exchange_rate_positive"),
        sa.ForeignKeyConstraint(
            ["created_by_id"], ["users.id"], ondelete="SET NULL", use_alter=True
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "from_currency",
            "to_currency",
            "rate_date",
            "rate_type",
            name="uq_exchange_rate_pair_date_type",
        ),
    )
    op.create_table(
        "intercompany_accounts",
        sa.Column("group_id", sa.Uuid(), nullable=False),
        sa.Column("from_entity_id", sa.Uuid(), nullable=False),
        sa.Column("to_entity_id", sa.Uuid(), nullable=False),
        sa.Column("from_account_id", sa.Uuid(), nullable=False),
        sa.Column("to_account_id", sa.Uuid(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("created_by_id", sa.Uuid(), nullable=True),
        sa.CheckConstraint(
            "from_entity_id <> to_entity_id",
            name="ck_intercompany_account_entity_pair",
        ),
        sa.ForeignKeyConstraint(
            ["created_by_id"], ["users.id"], ondelete="SET NULL", use_alter=True
        ),
        sa.ForeignKeyConstraint(
            ["from_account_id"], ["chart_of_accounts.id"], ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["from_entity_id"], ["companies.id"], ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["group_id"], ["reporting_groups.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["to_account_id"], ["chart_of_accounts.id"], ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["to_entity_id"], ["companies.id"], ondelete="RESTRICT"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "group_id",
            "from_entity_id",
            "to_entity_id",
            "from_account_id",
            name="uq_intercompany_account_mapping",
        ),
    )
    op.create_index(
        op.f("ix_intercompany_accounts_from_entity_id"),
        "intercompany_accounts",
        ["from_entity_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_intercompany_accounts_to_entity_id"),
        "intercompany_accounts",
        ["to_entity_id"],
        unique=False,
    )
    op.create_table(
        "intercompany_transactions",
        sa.Column("group_id", sa.Uuid(), nullable=False),
        sa.Column("from_entity_id", sa.Uuid(), nullable=False),
        sa.Column("to_entity_id", sa.Uuid(), nullable=False),
        sa.Column("transaction_date", sa.Date(), nullable=False),
        sa.Column("doc_type", sa.String(length=30), nullable=False),
        sa.Column("doc_number", sa.String(length=50), nullable=False),
        sa.Column("amount", sa.Numeric(precision=18, scale=4), nullable=False),
        sa.Column("currency", sa.String(length=3), nullable=False),
        sa.Column(
            "amount_in_group_ccy",
            sa.Numeric(precision=18, scale=4),
            nullable=False,
        ),
        sa.Column("is_eliminated", sa.Boolean(), nullable=False),
        sa.Column(
            "eliminated_at", sa.DateTime(timezone=True), nullable=True
        ),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("created_by_id", sa.Uuid(), nullable=True),
        sa.CheckConstraint(
            "amount > 0",
            name="ck_intercompany_transaction_positive_amount",
        ),
        sa.CheckConstraint(
            "from_entity_id <> to_entity_id",
            name="ck_intercompany_transaction_entity_pair",
        ),
        sa.ForeignKeyConstraint(
            ["created_by_id"], ["users.id"], ondelete="SET NULL", use_alter=True
        ),
        sa.ForeignKeyConstraint(
            ["from_entity_id"], ["companies.id"], ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["group_id"], ["reporting_groups.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["to_entity_id"], ["companies.id"], ondelete="RESTRICT"
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_intercompany_transactions_from_entity_id"),
        "intercompany_transactions",
        ["from_entity_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_intercompany_transactions_to_entity_id"),
        "intercompany_transactions",
        ["to_entity_id"],
        unique=False,
    )
    op.create_index(
        "ix_intercompany_transaction_group_date",
        "intercompany_transactions",
        ["group_id", "transaction_date"],
        unique=False,
    )

    # ``AuditMixin.created_by_id`` is deferred (``use_alter=True``), so
    # ``op.create_table`` never emits its foreign key. Written out per table so
    # the constraint names stay greppable for the drift guard in tests.
    op.create_foreign_key(
        "fk_exchange_rates_created_by_id",
        "exchange_rates",
        "users",
        ["created_by_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_foreign_key(
        "fk_intercompany_accounts_created_by_id",
        "intercompany_accounts",
        "users",
        ["created_by_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_foreign_key(
        "fk_intercompany_transactions_created_by_id",
        "intercompany_transactions",
        "users",
        ["created_by_id"],
        ["id"],
        ondelete="SET NULL",
    )


def downgrade() -> None:
    for table in reversed(NEW_TABLES):
        op.drop_constraint(
            f"fk_{table}_created_by_id", table, type_="foreignkey"
        )
    op.drop_index(
        "ix_intercompany_transaction_group_date",
        table_name="intercompany_transactions",
    )
    op.drop_index(
        op.f("ix_intercompany_transactions_to_entity_id"),
        table_name="intercompany_transactions",
    )
    op.drop_index(
        op.f("ix_intercompany_transactions_from_entity_id"),
        table_name="intercompany_transactions",
    )
    op.drop_table("intercompany_transactions")
    op.drop_index(
        op.f("ix_intercompany_accounts_to_entity_id"),
        table_name="intercompany_accounts",
    )
    op.drop_index(
        op.f("ix_intercompany_accounts_from_entity_id"),
        table_name="intercompany_accounts",
    )
    op.drop_table("intercompany_accounts")
    op.drop_table("exchange_rates")
    # Dropping a table does not drop the enum type it used.
    op.execute("DROP TYPE IF EXISTS translationtype")


