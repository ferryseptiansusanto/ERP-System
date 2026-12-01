"""Add hierarchical roles and scoped user assignments.

Revision ID: a6c21e90bd34
Revises: b2d5a71f9c38
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "a6c21e90bd34"
down_revision: Union[str, Sequence[str], None] = "b2d5a71f9c38"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

permission_effect = postgresql.ENUM(
    "ALLOW", "DENY", name="permissioneffect", create_type=False
)


def upgrade() -> None:
    op.add_column(
        "roles",
        sa.Column("hierarchy_level", sa.Integer(), nullable=False, server_default="4"),
    )
    op.add_column(
        "roles",
        sa.Column(
            "scope_type", sa.String(length=20), nullable=False, server_default="BRANCH"
        ),
    )
    op.add_column(
        "users",
        sa.Column(
            "is_superadmin", sa.Boolean(), nullable=False, server_default=sa.false()
        ),
    )

    roles = sa.table(
        "roles",
        sa.column("code", sa.String()),
        sa.column("hierarchy_level", sa.Integer()),
        sa.column("scope_type", sa.String()),
    )
    op.execute(
        roles.update()
        .where(roles.c.code == "admin")
        .values(hierarchy_level=1, scope_type="GLOBAL")
    )
    op.execute(
        roles.update()
        .where(roles.c.code == "manager")
        .values(hierarchy_level=3, scope_type="BRANCH")
    )
    op.execute(
        roles.update()
        .where(roles.c.code == "kasir")
        .values(hierarchy_level=4, scope_type="BRANCH")
    )
    op.alter_column("roles", "hierarchy_level", server_default=None)
    op.alter_column("roles", "scope_type", server_default=None)
    op.alter_column("users", "is_superadmin", server_default=None)

    permission_effect.create(op.get_bind(), checkfirst=True)
    op.create_table(
        "user_assignments",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("company_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("default_branch_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "is_all_branches",
            sa.Boolean(),
            nullable=False,
            server_default=sa.false(),
        ),
        sa.Column("is_default", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.ForeignKeyConstraint(
            ["company_id"], ["companies.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["default_branch_id", "company_id"],
            ["branches.id", "branches.company_id"],
            name="fk_user_assignment_default_branch_company",
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("id", "company_id", name="uq_user_assignment_id_company"),
        sa.UniqueConstraint(
            "user_id", "company_id", name="uq_user_assignment_company"
        ),
    )
    op.create_table(
        "user_assignment_branches",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("assignment_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("company_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("branch_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["assignment_id", "company_id"],
            ["user_assignments.id", "user_assignments.company_id"],
            name="fk_user_assignment_branch_assignment_company",
        ),
        sa.ForeignKeyConstraint(
            ["branch_id", "company_id"],
            ["branches.id", "branches.company_id"],
            name="fk_user_assignment_branch_branch_company",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "assignment_id", "branch_id", name="uq_user_assignment_branch"
        ),
    )
    op.create_table(
        "user_assignment_roles",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("assignment_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("role_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["assignment_id"], ["user_assignments.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["role_id"], ["roles.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "assignment_id", "role_id", name="uq_user_assignment_role"
        ),
    )
    op.create_table(
        "user_permission_overrides",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("permission_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("effect", permission_effect, nullable=False),
        sa.ForeignKeyConstraint(
            ["permission_id"], ["permissions.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", "permission_id", name="uq_user_permission"),
    )


def downgrade() -> None:
    op.drop_table("user_permission_overrides")
    op.drop_table("user_assignment_roles")
    op.drop_table("user_assignment_branches")
    op.drop_table("user_assignments")
    permission_effect.drop(op.get_bind(), checkfirst=True)
    op.drop_column("users", "is_superadmin")
    op.drop_column("roles", "scope_type")
    op.drop_column("roles", "hierarchy_level")
