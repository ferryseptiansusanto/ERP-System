"""Constraint tests for the multi-currency and intercompany domain.

Pure unit tests: they never open a database connection. They assert that the
three mapped tables declare the guards required by
``.cline/rules/21-multi-currency.md`` and ``.cline/rules/22-intercompany.md``:

* ``exchange_rates`` — a rate is positive, the pair is not an identity, and
  ``(from_currency, to_currency, rate_date, rate_type)`` is unique,
* ``intercompany_accounts`` — both entities differ and the mapping is unique per
  direction,
* ``intercompany_transactions`` — both entities differ, the amount is positive,
  and money uses ``Numeric(18, 4)``.

The PostgreSQL DDL is compiled from the metadata as well, so a guard that exists
only in Python is caught here. Constraint drift against the Alembic revision is
checked too: the revision is hand-written, so renaming a constraint without
touching it would leave PostgreSQL enforcing the old rule.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from sqlalchemy import CheckConstraint, UniqueConstraint
from sqlalchemy.dialects import postgresql
from sqlalchemy.schema import CreateTable
from sqlalchemy.sql.schema import Table

import model
from model import Base
from model.base import TranslationType

#: Tables owned by these domains, in creation order.
NEW_TABLES = (
    "exchange_rates",
    "intercompany_accounts",
    "intercompany_transactions",
)

#: Columns every ``AuditMixin`` table must carry.
AUDIT_COLUMNS = ("id", "is_active", "created_at", "updated_at", "created_by_id")

#: Classes the package barrel must re-export.
NEW_CLASSES = ("ExchangeRate", "IntercompanyAccount", "IntercompanyTransaction")


# ----------------------------------------------------------------------
# Helpers
# ----------------------------------------------------------------------
def _table(name: str) -> Table:
    """Return the mapped table ``name``; fail loudly when it is missing."""
    assert name in Base.metadata.tables, (
        f"tabel {name} tidak terdaftar di Base.metadata; apakah model domain "
        "sudah diimpor lewat barrel model/__init__.py?"
    )
    return Base.metadata.tables[name]


def _normalize(sql: object) -> str:
    """Collapse whitespace so a multi-line constraint reads as one line."""
    return " ".join(str(sql).split())


def _check(name: str, constraint_name: str) -> str:
    """Return the normalised SQL of the named ``CheckConstraint``."""
    for constraint in _table(name).constraints:
        if (
            isinstance(constraint, CheckConstraint)
            and constraint.name == constraint_name
        ):
            return _normalize(constraint.sqltext)
    pytest.fail(f"{name} tidak mendeklarasikan CheckConstraint {constraint_name}")


def _unique(name: str, constraint_name: str) -> tuple[str, ...]:
    """Return the column names of the named ``UniqueConstraint``."""
    for constraint in _table(name).constraints:
        if (
            isinstance(constraint, UniqueConstraint)
            and constraint.name == constraint_name
        ):
            return tuple(column.name for column in constraint.columns)
    pytest.fail(f"{name} tidak mendeklarasikan UniqueConstraint {constraint_name}")


def _foreign_keys(name: str, column_name: str) -> list:
    """Return every ``ForeignKey`` declared on ``name.column_name``."""
    return [fk for fk in _table(name).foreign_keys if fk.parent.name == column_name]


def _postgres_ddl(name: str) -> str:
    """Render ``CREATE TABLE`` for PostgreSQL without connecting anywhere."""
    return str(CreateTable(_table(name)).compile(dialect=postgresql.dialect()))


# ----------------------------------------------------------------------
# Happy path: the schema is complete and wired correctly
# ----------------------------------------------------------------------
@pytest.mark.parametrize("name", NEW_TABLES)
def test_new_table_is_registered_on_the_metadata(name: str) -> None:
    """Every new table reaches ``Base.metadata`` (Alembic depends on it)."""
    assert _table(name).name == name


def test_new_classes_are_exported_from_the_package() -> None:
    """The barrel exposes the classes so ``from model import ...`` works."""
    for class_name in NEW_CLASSES:
        assert hasattr(model, class_name), f"model tidak mengekspor {class_name}"
        assert class_name in model.__all__, f"{class_name} tidak ada di model.__all__"
    assert model.ExchangeRate.__tablename__ == "exchange_rates"
    assert model.IntercompanyAccount.__tablename__ == "intercompany_accounts"
    assert (
        model.IntercompanyTransaction.__tablename__
        == "intercompany_transactions"
    )


@pytest.mark.parametrize("name", NEW_TABLES)
def test_new_table_carries_the_audit_columns(name: str) -> None:
    """Each table inherits ``AuditMixin`` instead of re-declaring timestamps."""
    table = _table(name)
    missing = [column for column in AUDIT_COLUMNS if column not in table.c]
    assert missing == [], f"{name} kehilangan kolom audit {missing}"


@pytest.mark.parametrize("name", NEW_TABLES)
def test_new_table_is_not_company_or_branch_scoped(name: str) -> None:
    """These tables span companies, so ``BranchScopedMixin`` must not apply."""
    table = _table(name)
    assert "company_id" not in table.c
    assert "branch_id" not in table.c


def test_translation_type_enum_has_three_values() -> None:
    """Closing for the balance sheet, average for P&L, historical for equity."""
    assert [member.value for member in TranslationType] == [
        "CLOSING",
        "AVERAGE",
        "HISTORICAL",
    ]


def test_exchange_rate_uses_numeric_18_6() -> None:
    """A rate keeps 6 decimals and is never a ``float`` column."""
    column = _table("exchange_rates").c.rate
    assert column.type.precision == 18
    assert column.type.scale == 6
    assert column.nullable is False


def test_exchange_rate_is_a_native_postgres_enum() -> None:
    """``rate_type`` is an enum type, not free text."""
    column_type = _table("exchange_rates").c.rate_type.type
    assert column_type.name == "translationtype"
    assert list(column_type.enums) == ["CLOSING", "AVERAGE", "HISTORICAL"]
    assert "rate_type translationtype NOT NULL" in _postgres_ddl("exchange_rates")


def test_exchange_rate_natural_key_is_unique() -> None:
    """One rate per pair, date, and purpose."""
    assert _unique(
        "exchange_rates", "uq_exchange_rate_pair_date_type"
    ) == ("from_currency", "to_currency", "rate_date", "rate_type")


def test_intercompany_money_uses_numeric_18_4() -> None:
    """Both transaction amounts keep 4 decimals."""
    table = _table("intercompany_transactions")
    for column_name in ("amount", "amount_in_group_ccy"):
        column = table.c[column_name]
        assert column.type.precision == 18
        assert column.type.scale == 4
        assert column.nullable is False


def test_elimination_flags_default_to_open() -> None:
    """A new transaction starts open and has no elimination timestamp."""
    table = _table("intercompany_transactions")
    assert table.c.is_eliminated.default.arg is False
    assert table.c.is_eliminated.nullable is False
    assert table.c.eliminated_at.nullable is True


def test_intercompany_account_mapping_is_unique() -> None:
    """One mapping per group, direction, and source account."""
    assert _unique(
        "intercompany_accounts", "uq_intercompany_account_mapping"
    ) == ("group_id", "from_entity_id", "to_entity_id", "from_account_id")


def test_intercompany_foreign_keys() -> None:
    """The rows hang off a group, two companies, and two accounts."""
    group_fk = _foreign_keys("intercompany_transactions", "group_id")
    assert len(group_fk) == 1
    assert group_fk[0].column.table.name == "reporting_groups"
    assert group_fk[0].ondelete == "CASCADE"

    for column_name in ("from_entity_id", "to_entity_id"):
        foreign_keys = _foreign_keys("intercompany_accounts", column_name)
        assert len(foreign_keys) == 1
        assert foreign_keys[0].column.table.name == "companies"
        assert foreign_keys[0].ondelete == "RESTRICT"

    for column_name in ("from_account_id", "to_account_id"):
        foreign_keys = _foreign_keys("intercompany_accounts", column_name)
        assert len(foreign_keys) == 1
        assert foreign_keys[0].column.table.name == "chart_of_accounts"
        assert foreign_keys[0].ondelete == "RESTRICT"


# ----------------------------------------------------------------------
# Negative cases: the schema rejects the invalid row
# ----------------------------------------------------------------------
def test_identity_exchange_rate_is_rejected() -> None:
    """USD -> USD is 1 and must never be stored as a competing row."""
    assert _check(
        "exchange_rates", "ck_exchange_rate_currency_pair"
    ) == "from_currency <> to_currency"


def test_non_positive_exchange_rate_is_rejected() -> None:
    """A zero or negative rate would silently erase an amount."""
    assert _check("exchange_rates", "ck_exchange_rate_positive") == "rate > 0"


@pytest.mark.parametrize(
    ("table_name", "constraint_name"),
    [
        ("intercompany_accounts", "ck_intercompany_account_entity_pair"),
        ("intercompany_transactions", "ck_intercompany_transaction_entity_pair"),
    ],
)
def test_intercompany_entity_pair_cannot_repeat(
    table_name: str, constraint_name: str
) -> None:
    """A transaction from an entity to itself is not intercompany."""
    assert _check(table_name, constraint_name) == "from_entity_id <> to_entity_id"


def test_non_positive_intercompany_amount_is_rejected() -> None:
    """A zero amount carries no balance to eliminate."""
    assert _check(
        "intercompany_transactions",
        "ck_intercompany_transaction_positive_amount",
    ) == "amount > 0"


# ----------------------------------------------------------------------
# The guards must reach PostgreSQL, not only the Python class
# ----------------------------------------------------------------------
CHECK_CONSTRAINTS = (
    ("exchange_rates", "ck_exchange_rate_currency_pair"),
    ("exchange_rates", "ck_exchange_rate_positive"),
    ("intercompany_accounts", "ck_intercompany_account_entity_pair"),
    ("intercompany_transactions", "ck_intercompany_transaction_entity_pair"),
    ("intercompany_transactions", "ck_intercompany_transaction_positive_amount"),
)


@pytest.mark.parametrize(("table_name", "constraint_name"), CHECK_CONSTRAINTS)
def test_postgres_ddl_emits_every_check_constraint(
    table_name: str, constraint_name: str
) -> None:
    """A constraint that never reaches the DDL protects nothing."""
    ddl = _postgres_ddl(table_name)
    assert f"CONSTRAINT {constraint_name} CHECK" in ddl


# ----------------------------------------------------------------------
# Guards that keep the constraint set from silently drifting
# ----------------------------------------------------------------------
#: Active revisions only; ``_archive`` is not loaded by Alembic either.
VERSIONS_DIR = Path(__file__).resolve().parents[2] / "alembic" / "versions"


def _migration_sources() -> str:
    """Concatenate every active revision so later ones still count."""
    return "\n".join(
        path.read_text(encoding="utf-8")
        for path in sorted(VERSIONS_DIR.glob("*.py"))
    )


def test_every_named_constraint_reaches_a_migration() -> None:
    """A guard that exists only on the mapped class protects nothing."""
    sources = _migration_sources()
    missing = [
        constraint.name
        for table_name in NEW_TABLES
        for constraint in _table(table_name).constraints
        if isinstance(constraint, (CheckConstraint, UniqueConstraint))
        and constraint.name
        and constraint.name not in sources
    ]
    assert missing == [], f"constraint belum ada di migrasi: {missing}"


def test_created_by_id_foreign_keys_are_created_explicitly() -> None:
    """``AuditMixin`` defers its FK, so ``op.create_table`` never emits it."""
    sources = _migration_sources()
    missing = [
        table
        for table in NEW_TABLES
        if f"fk_{table}_created_by_id" not in sources
    ]
    assert missing == [], (
        f"{missing} tidak punya create_foreign_key created_by_id eksplisit"
    )


def test_new_tables_and_enum_are_in_the_migration() -> None:
    """Autogenerate is not used here: the revision is written by hand."""
    sources = _migration_sources()
    for table in NEW_TABLES:
        assert f'"{table}"' in sources, f"{table} belum ada di migrasi"
    assert "translationtype" in sources
    assert "DROP TYPE IF EXISTS translationtype" in sources


def test_intercompany_group_date_index_is_in_the_migration() -> None:
    """The pair/date query of the reconciliation needs its index."""
    assert (
        "ix_intercompany_transaction_group_date" in _migration_sources()
    )


