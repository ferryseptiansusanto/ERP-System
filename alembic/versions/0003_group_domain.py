"""Group domain: reporting_groups, shareholders, ownerships, group_memberships.

Tahap 4 — PSAK 65 / IFRS 10 control structure. Tables are created in dependency
order: ``reporting_groups`` (only a nullable FK to ``companies``), then
``shareholders``, then the two bridge tables.

The check constraints mirror ``model/group.py`` exactly:

* ``ck_reporting_group_type_parent`` — a LEGAL group needs a parent entity,
  a MANAGERIAL group must not have one.
* ``ck_ownership_direct_pct`` / ``ck_ownership_effective_pct`` /
  ``ck_ownership_control_pct`` / ``ck_group_membership_ownership_pct`` —
  the percentage lies in ``(0, 100]``, so 0 % and 100 % are treated
  asymmetrically on purpose (a 0 % row carries no information).
* ``ck_ownership_period`` / ``ck_group_membership_period`` — ``effective_to``
  may never precede ``effective_from``.
* ``ck_group_membership_parent_not_self`` — an entity cannot hold itself, which
  keeps the recursive ownership traversal free of trivial cycles.

``group_type`` is the ``grouptype`` PostgreSQL enum; the downgrade drops the
type explicitly because dropping a table does not drop its types.

Revision ID: 0003_group_domain
Revises: 0002_user_context_preferences
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "0003_group_domain"
down_revision: Union[str, Sequence[str], None] = "0002_user_context_preferences"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "reporting_groups",
        sa.Column("code", sa.String(length=20), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column(
            "group_type",
            sa.Enum("LEGAL", "MANAGERIAL", name="grouptype"),
            nullable=False,
        ),
        sa.Column("parent_entity_id", sa.Uuid(), nullable=True),
        sa.Column("reporting_currency", sa.String(length=3), nullable=False),
        sa.Column("consolidation_policy", sa.JSON(), nullable=True),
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
            "(group_type = 'LEGAL' AND parent_entity_id IS NOT NULL) "
            "OR (group_type = 'MANAGERIAL' AND parent_entity_id IS NULL)",
            name="ck_reporting_group_type_parent",
        ),
        sa.ForeignKeyConstraint(
            ["created_by_id"], ["users.id"], ondelete="SET NULL", use_alter=True
        ),
        sa.ForeignKeyConstraint(
            ["parent_entity_id"], ["companies.id"], ondelete="RESTRICT"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("code"),
    )
    op.create_table(
        "shareholders",
        sa.Column("shareholder_type", sa.String(length=30), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("identity_number", sa.String(length=50), nullable=True),
        sa.Column("entity_id", sa.Uuid(), nullable=True),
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
        sa.ForeignKeyConstraint(
            ["created_by_id"], ["users.id"], ondelete="SET NULL", use_alter=True
        ),
        sa.ForeignKeyConstraint(["entity_id"], ["companies.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_table(
        "ownerships",
        sa.Column("shareholder_id", sa.Uuid(), nullable=False),
        sa.Column("entity_id", sa.Uuid(), nullable=False),
        sa.Column(
            "direct_pct", sa.Numeric(precision=6, scale=3), nullable=False
        ),
        sa.Column(
            "effective_pct", sa.Numeric(precision=6, scale=3), nullable=False
        ),
        sa.Column(
            "control_pct", sa.Numeric(precision=6, scale=3), nullable=False
        ),
        sa.Column("has_control", sa.Boolean(), nullable=False),
        sa.Column("effective_from", sa.Date(), nullable=False),
        sa.Column("effective_to", sa.Date(), nullable=True),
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
            "direct_pct > 0 AND direct_pct <= 100", name="ck_ownership_direct_pct"
        ),
        sa.CheckConstraint(
            "effective_pct > 0 AND effective_pct <= 100",
            name="ck_ownership_effective_pct",
        ),
        sa.CheckConstraint(
            "control_pct > 0 AND control_pct <= 100", name="ck_ownership_control_pct"
        ),
        sa.CheckConstraint(
            "effective_to IS NULL OR effective_to >= effective_from",
            name="ck_ownership_period",
        ),
        sa.ForeignKeyConstraint(
            ["created_by_id"], ["users.id"], ondelete="SET NULL", use_alter=True
        ),
        sa.ForeignKeyConstraint(
            ["entity_id"], ["companies.id"], ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["shareholder_id"], ["shareholders.id"], ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "shareholder_id",
            "entity_id",
            "effective_from",
            name="uq_ownership_shareholder_entity_period",
        ),
    )
    op.create_index(
        op.f("ix_ownerships_entity_id"), "ownerships", ["entity_id"], unique=False
    )
    op.create_table(
        "group_memberships",
        sa.Column("group_id", sa.Uuid(), nullable=False),
        sa.Column("entity_id", sa.Uuid(), nullable=False),
        sa.Column("parent_entity_id", sa.Uuid(), nullable=True),
        sa.Column(
            "ownership_pct", sa.Numeric(precision=6, scale=3), nullable=False
        ),
        sa.Column("effective_from", sa.Date(), nullable=False),
        sa.Column("effective_to", sa.Date(), nullable=True),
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
            "ownership_pct > 0 AND ownership_pct <= 100",
            name="ck_group_membership_ownership_pct",
        ),
        sa.CheckConstraint(
            "effective_to IS NULL OR effective_to >= effective_from",
            name="ck_group_membership_period",
        ),
        sa.CheckConstraint(
            "parent_entity_id IS NULL OR parent_entity_id <> entity_id",
            name="ck_group_membership_parent_not_self",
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
        sa.ForeignKeyConstraint(
            ["parent_entity_id"], ["companies.id"], ondelete="RESTRICT"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "group_id",
            "entity_id",
            "effective_from",
            name="uq_group_membership_group_entity_period",
        ),
    )
    op.create_index(
        op.f("ix_group_memberships_entity_id"),
        "group_memberships",
        ["entity_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(
        op.f("ix_group_memberships_entity_id"), table_name="group_memberships"
    )
    op.drop_table("group_memberships")
    op.drop_index(op.f("ix_ownerships_entity_id"), table_name="ownerships")
    op.drop_table("ownerships")
    op.drop_table("shareholders")
    op.drop_table("reporting_groups")
    # Dropping a table does not drop the enum type it used.
    op.execute("DROP TYPE IF EXISTS grouptype")
