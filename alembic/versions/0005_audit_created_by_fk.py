"""Add the missing ``created_by_id`` foreign keys of the baseline tables.

``0001_baseline`` declared ``created_by_id`` with ``use_alter=True`` inside
``op.create_table``. SQLAlchemy skips a deferred foreign key while compiling
``CREATE TABLE`` and Alembic's ``op.create_table`` never emits the deferred
``ALTER TABLE``, so a database created from the baseline carries 20 columns
without their constraint - that is why ``alembic check`` reported 20 ``add_fk``
operations on a fresh database (the long-lived development database only looked
clean because those constraints had been created there by another route).

Each call is therefore guarded by an inspection of the live schema:

* a database that already has a ``created_by_id`` foreign key to ``users`` is
  left untouched (no duplicate constraint, no-op), and
* a fresh database gets the constraint with an explicit name, so this revision
  can be reverted precisely.

Revision ID: 0005_audit_created_by_fk
Revises: 0004_group_created_by_fk
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "0005_audit_created_by_fk"
down_revision: Union[str, Sequence[str], None] = "0004_group_created_by_fk"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

#: Baseline tables that inherit ``AuditMixin`` (``user_context_preferences``
#: and the group tables are handled by ``0002``/``0004`` and have no
#: ``created_by_id`` column of their own).
AUDITED_TABLES = (
    "branches",
    "chart_of_accounts",
    "companies",
    "customer_invoices",
    "delivery_orders",
    "goods_receipts",
    "journal_entries",
    "partners",
    "product_categories",
    "products",
    "purchase_orders",
    "purchase_requests",
    "quotations",
    "roles",
    "sales_orders",
    "stock_moves",
    "stock_opnames",
    "uoms",
    "vendor_bills",
    "warehouses",
)


def _foreign_keys(table: str) -> list[dict]:
    """Foreign keys currently defined on ``table`` (fresh inspection)."""
    return sa.inspect(op.get_bind()).get_foreign_keys(table)


def _has_created_by_fk(table: str) -> bool:
    """True when ``table.created_by_id`` already references ``users``."""
    return any(
        fk.get("constrained_columns") == ["created_by_id"]
        and fk.get("referred_table") == "users"
        for fk in _foreign_keys(table)
    )


def _has_named_fk(table: str, name: str) -> bool:
    """True when this revision already created ``name`` on ``table``."""
    return any(fk.get("name") == name for fk in _foreign_keys(table))


def upgrade() -> None:
    for table in AUDITED_TABLES:
        if _has_created_by_fk(table):
            continue
        op.create_foreign_key(
            f"fk_{table}_created_by_id",
            table,
            "users",
            ["created_by_id"],
            ["id"],
            ondelete="SET NULL",
        )


def downgrade() -> None:
    for table in reversed(AUDITED_TABLES):
        name = f"fk_{table}_created_by_id"
        # Only drop what this revision added: a pre-existing constraint carries
        # a different (or no) name and must survive the downgrade.
        if not _has_named_fk(table, name):
            continue
        op.drop_constraint(name, table, type_="foreignkey")
