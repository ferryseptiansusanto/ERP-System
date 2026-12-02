"""Explicit ``created_by_id`` foreign keys for the group domain.

Root cause of the 4 ``add_fk`` operations reported by ``alembic check`` after
``0003_group_domain``:

``AuditMixin.created_by_id`` is declared as
``ForeignKey("users.id", ondelete="SET NULL", use_alter=True)``. SQLAlchemy
skips a ``use_alter`` foreign key while compiling ``CREATE TABLE`` (it defers
the constraint for tables that reference each other), and Alembic's
``DefaultImpl.create_table`` only emits ``CreateTable`` plus the indexes - it
never emits the deferred ``ALTER TABLE ADD CONSTRAINT``. The column therefore
sits in the database without its foreign key.

The archived revisions solved this the same way, with one ``create_foreign_key``
call per audited table (see ``_archive/9c51c3472398_purchasing_tables.py``):

    # Audit `created_by_id` foreign keys are created separately to resolve
    # the circular dependency introduced by the AuditMixin.

Every later table that inherits ``AuditMixin`` needs the same explicit call,
otherwise ``alembic check`` keeps reporting ``add_fk`` forever.

Revision ID: 0004_group_created_by_fk
Revises: 0003_group_domain
"""
from typing import Sequence, Union

from alembic import op


revision: str = "0004_group_created_by_fk"
down_revision: Union[str, Sequence[str], None] = "0003_group_domain"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

#: Tables introduced by ``0003_group_domain``; all inherit ``AuditMixin``.
GROUP_TABLES = (
    "reporting_groups",
    "shareholders",
    "ownerships",
    "group_memberships",
)


def upgrade() -> None:
    # Written out per table (no f-string loop) so the constraint names are
    # greppable in the revision and the unit-test drift guard can find them.
    op.create_foreign_key(
        "fk_reporting_groups_created_by_id",
        "reporting_groups",
        "users",
        ["created_by_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_foreign_key(
        "fk_shareholders_created_by_id",
        "shareholders",
        "users",
        ["created_by_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_foreign_key(
        "fk_ownerships_created_by_id",
        "ownerships",
        "users",
        ["created_by_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_foreign_key(
        "fk_group_memberships_created_by_id",
        "group_memberships",
        "users",
        ["created_by_id"],
        ["id"],
        ondelete="SET NULL",
    )


def downgrade() -> None:
    op.drop_constraint(
        "fk_group_memberships_created_by_id", "group_memberships", type_="foreignkey"
    )
    op.drop_constraint(
        "fk_ownerships_created_by_id", "ownerships", type_="foreignkey"
    )
    op.drop_constraint(
        "fk_shareholders_created_by_id", "shareholders", type_="foreignkey"
    )
    op.drop_constraint(
        "fk_reporting_groups_created_by_id", "reporting_groups", type_="foreignkey"
    )

