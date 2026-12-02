"""Two-level period closing and consolidation snapshots.

Tahap 6 — ``23-period-closing.md`` and ``16-model-group-consolidation.md``.
Five tables are created in dependency order:

1. ``period_closings`` — one status row per entity **or** group and period,
2. ``consolidation_snapshots`` — ownership and translated balances frozen at
   group closing,
3. ``acquisitions`` — the input of the goodwill calculation,
4. ``goodwills`` — consolidation-level goodwill per acquisition and group,
5. ``nci_calculations`` — non-controlling interest per member and period.

Guards mirror the mapped classes:

* ``uq_period_closing_scope_period`` — one authoritative status per scope/period,
* ``ck_period_closing_scope_type`` / ``ck_period_closing_period_format`` — the
  scope is ENTITY/GROUP and the period is ``YYYY-MM``,
* ``uq_consolidation_snapshot_group_period_entity`` — a snapshot is written once
  per member and period (a re-run updates it),
* ``ck_consolidation_snapshot_effective_pct`` — ownership lies in ``(0, 100]``,
* ``ck_acquisition_*`` / ``ck_goodwill_*`` — sane acquisition and impairment
  amounts,
* ``uq_nci_calculation_group_entity_period`` — one NCI row per member/period.

``closingstatus`` is the PostgreSQL enum of :class:`~model.base.ClosingStatus`.
The downgrade drops it explicitly because dropping a table does not drop its
types. ``created_by_id`` carries a deferred (``use_alter``) foreign key, which
``op.create_table`` never emits, so each one is created below like revisions
``0004``, ``0005`` and ``0006``.

Revision ID: 0008_period_closing_snapshot
Revises: 0007_document_currency
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "0008_period_closing_snapshot"
down_revision: Union[str, Sequence[str], None] = "0007_document_currency"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

#: Tables introduced by this revision; all inherit ``AuditMixin``.
NEW_TABLES = (
    "period_closings",
    "consolidation_snapshots",
    "acquisitions",
    "goodwills",
    "nci_calculations",
)

#: Audit columns shared by every table above.
AUDIT_COLUMNS = (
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
)


def upgrade() -> None:
    # ------------------------------------------------------------------
    # period_closings
    # ------------------------------------------------------------------
    op.create_table(
        "period_closings",
        sa.Column("scope_type", sa.String(length=10), nullable=False),
        sa.Column("scope_id", sa.Uuid(), nullable=False),
        sa.Column("period", sa.String(length=7), nullable=False),
        sa.Column(
            "status",
            sa.Enum("OPEN", "CLOSED", "LOCKED", name="closingstatus"),
            nullable=False,
        ),
        sa.Column("closed_by", sa.Uuid(), nullable=True),
        sa.Column(
            "closed_at", sa.DateTime(timezone=True), nullable=True
        ),
        sa.Column("notes", sa.Text(), nullable=True),
        *AUDIT_COLUMNS,
        sa.CheckConstraint(
            "scope_type IN ('ENTITY', 'GROUP')",
            name="ck_period_closing_scope_type",
        ),
        sa.CheckConstraint(
            "period ~ '^[0-9]{4}-(0[1-9]|1[0-2])$'",
            name="ck_period_closing_period_format",
        ),
        sa.ForeignKeyConstraint(
            ["closed_by"], ["users.id"], ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(
            ["created_by_id"], ["users.id"], ondelete="SET NULL", use_alter=True
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "scope_type",
            "scope_id",
            "period",
            name="uq_period_closing_scope_period",
        ),
    )
    op.create_index(
        op.f("ix_period_closings_scope_id"),
        "period_closings",
        ["scope_id"],
        unique=False,
    )

    # ------------------------------------------------------------------
    # consolidation_snapshots
    # ------------------------------------------------------------------
    op.create_table(
        "consolidation_snapshots",
        sa.Column("group_id", sa.Uuid(), nullable=False),
        sa.Column("period", sa.String(length=7), nullable=False),
        sa.Column("entity_id", sa.Uuid(), nullable=False),
        sa.Column(
            "effective_pct", sa.Numeric(precision=6, scale=3), nullable=False
        ),
        sa.Column("balances", sa.JSON(), nullable=False),
        *AUDIT_COLUMNS,
        sa.CheckConstraint(
            "effective_pct > 0 AND effective_pct <= 100",
            name="ck_consolidation_snapshot_effective_pct",
        ),
        sa.ForeignKeyConstraint(
            ["created_by_id"], ["users.id"], ondelete="SET NULL", use_alter=True
        ),
        sa.ForeignKeyConstraint(
            ["entity_id"], ["companies.id"], ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["group_id"], ["reporting_groups.id"], ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "group_id",
            "period",
            "entity_id",
            name="uq_consolidation_snapshot_group_period_entity",
        ),
    )
    op.create_index(
        op.f("ix_consolidation_snapshots_entity_id"),
        "consolidation_snapshots",
        ["entity_id"],
        unique=False,
    )
    # ------------------------------------------------------------------
    # acquisitions
    # ------------------------------------------------------------------
    op.create_table(
        "acquisitions",
        sa.Column("acquirer_entity_id", sa.Uuid(), nullable=False),
        sa.Column("acquired_entity_id", sa.Uuid(), nullable=False),
        sa.Column("acquisition_date", sa.Date(), nullable=False),
        sa.Column(
            "purchase_price", sa.Numeric(precision=18, scale=4), nullable=False
        ),
        sa.Column(
            "net_assets_fair_value",
            sa.Numeric(precision=18, scale=4),
            nullable=False,
        ),
        sa.Column(
            "ownership_pct", sa.Numeric(precision=6, scale=3), nullable=False
        ),
        *AUDIT_COLUMNS,
        sa.CheckConstraint(
            "acquirer_entity_id <> acquired_entity_id",
            name="ck_acquisition_entity_pair",
        ),
        sa.CheckConstraint(
            "ownership_pct > 0 AND ownership_pct <= 100",
            name="ck_acquisition_ownership_pct",
        ),
        sa.CheckConstraint(
            "purchase_price >= 0", name="ck_acquisition_purchase_price"
        ),
        sa.CheckConstraint(
            "net_assets_fair_value >= 0",
            name="ck_acquisition_net_assets_fair_value",
        ),
        sa.ForeignKeyConstraint(
            ["acquired_entity_id"], ["companies.id"], ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["acquirer_entity_id"], ["companies.id"], ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["created_by_id"], ["users.id"], ondelete="SET NULL", use_alter=True
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "acquirer_entity_id",
            "acquired_entity_id",
            "acquisition_date",
            name="uq_acquisition_acquirer_acquired_date",
        ),
    )
    op.create_index(
        op.f("ix_acquisitions_acquired_entity_id"),
        "acquisitions",
        ["acquired_entity_id"],
        unique=False,
    )

    # ------------------------------------------------------------------
    # goodwills
    # ------------------------------------------------------------------
    op.create_table(
        "goodwills",
        sa.Column("acquisition_id", sa.Uuid(), nullable=False),
        sa.Column("group_id", sa.Uuid(), nullable=False),
        sa.Column(
            "initial_amount", sa.Numeric(precision=18, scale=4), nullable=False
        ),
        sa.Column(
            "accumulated_impairment",
            sa.Numeric(precision=18, scale=4),
            nullable=False,
        ),
        *AUDIT_COLUMNS,
        sa.CheckConstraint(
            "initial_amount >= 0", name="ck_goodwill_initial_amount"
        ),
        sa.CheckConstraint(
            "accumulated_impairment >= 0",
            name="ck_goodwill_accumulated_impairment",
        ),
        sa.CheckConstraint(
            "accumulated_impairment <= initial_amount",
            name="ck_goodwill_impairment_within_initial",
        ),
        sa.ForeignKeyConstraint(
            ["acquisition_id"], ["acquisitions.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["created_by_id"], ["users.id"], ondelete="SET NULL", use_alter=True
        ),
        sa.ForeignKeyConstraint(
            ["group_id"], ["reporting_groups.id"], ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "acquisition_id",
            "group_id",
            name="uq_goodwill_acquisition_group",
        ),
    )
    op.create_index(
        op.f("ix_goodwills_group_id"), "goodwills", ["group_id"], unique=False
    )

    # ------------------------------------------------------------------
    # nci_calculations
    # ------------------------------------------------------------------
    op.create_table(
        "nci_calculations",
        sa.Column("group_id", sa.Uuid(), nullable=False),
        sa.Column("entity_id", sa.Uuid(), nullable=False),
        sa.Column("period", sa.String(length=7), nullable=False),
        sa.Column("nci_pct", sa.Numeric(precision=6, scale=3), nullable=False),
        sa.Column(
            "nci_profit_share",
            sa.Numeric(precision=18, scale=4),
            nullable=False,
        ),
        sa.Column(
            "nci_equity_share",
            sa.Numeric(precision=18, scale=4),
            nullable=False,
        ),
        *AUDIT_COLUMNS,
        sa.CheckConstraint(
            "nci_pct >= 0 AND nci_pct <= 100",
            name="ck_nci_calculation_pct",
        ),
        sa.ForeignKeyConstraint(
            ["created_by_id"], ["users.id"], ondelete="SET NULL", use_alter=True
        ),
        sa.ForeignKeyConstraint(
            ["entity_id"], ["companies.id"], ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["group_id"], ["reporting_groups.id"], ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "group_id",
            "entity_id",
            "period",
            name="uq_nci_calculation_group_entity_period",
        ),
    )
    op.create_index(
        op.f("ix_nci_calculations_entity_id"),
        "nci_calculations",
        ["entity_id"],
        unique=False,
    )

    # ``AuditMixin.created_by_id`` is deferred (``use_alter=True``), so
    # ``op.create_table`` never emits its foreign key. Written out per table so
    # the constraint names stay greppable for the drift guard in tests.
    op.create_foreign_key(
        "fk_period_closings_created_by_id",
        "period_closings",
        "users",
        ["created_by_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_foreign_key(
        "fk_consolidation_snapshots_created_by_id",
        "consolidation_snapshots",
        "users",
        ["created_by_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_foreign_key(
        "fk_acquisitions_created_by_id",
        "acquisitions",
        "users",
        ["created_by_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_foreign_key(
        "fk_goodwills_created_by_id",
        "goodwills",
        "users",
        ["created_by_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_foreign_key(
        "fk_nci_calculations_created_by_id",
        "nci_calculations",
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
        op.f("ix_nci_calculations_entity_id"),
        table_name="nci_calculations",
    )
    op.drop_table("nci_calculations")

    op.drop_index(op.f("ix_goodwills_group_id"), table_name="goodwills")
    op.drop_table("goodwills")

    op.drop_index(
        op.f("ix_acquisitions_acquired_entity_id"), table_name="acquisitions"
    )
    op.drop_table("acquisitions")

    op.drop_index(
        op.f("ix_consolidation_snapshots_entity_id"),
        table_name="consolidation_snapshots",
    )
    op.drop_table("consolidation_snapshots")

    op.drop_index(
        op.f("ix_period_closings_scope_id"), table_name="period_closings"
    )
    op.drop_table("period_closings")

    # Dropping a table does not drop the enum type it used.
    op.execute("DROP TYPE IF EXISTS closingstatus")

