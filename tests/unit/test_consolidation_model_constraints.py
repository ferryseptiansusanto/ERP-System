"""Constraint tests for the period-closing and consolidation domain.

Pure unit tests: they never open a database connection. They assert that the
five tables of ``16-model-group-consolidation.md`` declare the guards required by
``23-period-closing.md``:

* ``period_closings`` — one status row per ``(scope_type, scope_id, period)``,
  the scope really is ENTITY/GROUP, the period is ``YYYY-MM``, and the status is
  a native ``closingstatus`` enum,
* ``consolidation_snapshots`` — one snapshot per group/period/entity with an
  ownership percentage in ``(0, 100]``,
* ``acquisitions`` / ``goodwills`` — sane acquisition and impairment amounts,
* ``nci_calculations`` — one NCI row per group/entity/period.

The PostgreSQL DDL is compiled from the metadata as well, so a guard that exists
only in Python is caught here. Constraint drift against the Alembic revision is
checked too: the revision is hand-written, so renaming a constraint without
touching it would leave PostgreSQL enforcing the old rule.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from sqlalchemy import CheckConstraint, JSON, UniqueConstraint
from sqlalchemy.dialects import postgresql
from sqlalchemy.schema import CreateTable
from sqlalchemy.sql.schema import Table

import model
from model import Base
from model.base import ClosingStatus

#: Tables owned by this domain, in creation order.
NEW_TABLES = (
    "period_closings",
    "consolidation_snapshots",
    "acquisitions",
    "goodwills",
    "nci_calculations",
)

#: Columns every ``AuditMixin`` table must carry.
AUDIT_COLUMNS = ("id", "is_active", "created_at", "updated_at", "created_by_id")

#: Classes the package barrel must re-export.
NEW_CLASSES = (
    "PeriodClosing",
    "ConsolidationSnapshot",
    "Acquisition",
    "Goodwill",
    "NciCalculation",
)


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
    assert model.PeriodClosing.__tablename__ == "period_closings"
    assert model.ConsolidationSnapshot.__tablename__ == "consolidation_snapshots"
    assert model.Acquisition.__tablename__ == "acquisitions"
    assert model.Goodwill.__tablename__ == "goodwills"
    assert model.NciCalculation.__tablename__ == "nci_calculations"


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


def test_closing_status_enum_has_three_values() -> None:
    """A period is either open, closed (adjustments only), or locked."""
    assert [member.value for member in ClosingStatus] == [
        "OPEN",
        "CLOSED",
        "LOCKED",
    ]


def test_period_closing_status_is_a_native_postgres_enum() -> None:
    """``status`` is an enum type, not free text."""
    column_type = _table("period_closings").c.status.type
    assert column_type.name == "closingstatus"
    assert list(column_type.enums) == ["OPEN", "CLOSED", "LOCKED"]
    assert "status closingstatus NOT NULL" in _postgres_ddl("period_closings")


def test_period_closing_natural_key_is_unique() -> None:
    """One authoritative status per scope and period."""
    assert _unique(
        "period_closings", "uq_period_closing_scope_period"
    ) == ("scope_type", "scope_id", "period")


def test_snapshot_natural_key_is_unique() -> None:
    """One snapshot per group, period, and member entity."""
    assert _unique(
        "consolidation_snapshots",
        "uq_consolidation_snapshot_group_period_entity",
    ) == ("group_id", "period", "entity_id")


def test_snapshot_balances_use_json_and_percentage_uses_numeric() -> None:
    """Balances are a JSON document; ownership keeps 3 decimals."""
    table = _table("consolidation_snapshots")
    assert isinstance(table.c.balances.type, JSON)
    assert table.c.balances.nullable is False
    assert table.c.effective_pct.type.precision == 6
    assert table.c.effective_pct.type.scale == 3


def test_money_and_percentage_precision() -> None:
    """Money is ``Numeric(18, 4)`` and percentages ``Numeric(6, 3)``."""
    for column_name in ("purchase_price", "net_assets_fair_value"):
        column = _table("acquisitions").c[column_name]
        assert column.type.precision == 18
        assert column.type.scale == 4
    assert _table("acquisitions").c.ownership_pct.type.precision == 6
    assert _table("acquisitions").c.ownership_pct.type.scale == 3

    goodwill = _table("goodwills")
    for column_name in ("initial_amount", "accumulated_impairment"):
        assert goodwill.c[column_name].type.precision == 18
        assert goodwill.c[column_name].type.scale == 4

    nci = _table("nci_calculations")
    assert nci.c.nci_pct.type.precision == 6
    assert nci.c.nci_pct.type.scale == 3
    for column_name in ("nci_profit_share", "nci_equity_share"):
        assert nci.c[column_name].type.precision == 18
        assert nci.c[column_name].type.scale == 4


def test_acquisition_and_nci_natural_keys_are_unique() -> None:
    """An acquisition repeats once; an NCI row repeats per member/period."""
    assert _unique(
        "acquisitions", "uq_acquisition_acquirer_acquired_date"
    ) == ("acquirer_entity_id", "acquired_entity_id", "acquisition_date")
    assert _unique(
        "nci_calculations", "uq_nci_calculation_group_entity_period"
    ) == ("group_id", "entity_id", "period")
    assert _unique(
        "goodwills", "uq_goodwill_acquisition_group"
    ) == ("acquisition_id", "group_id")


def test_period_closing_foreign_keys() -> None:
    """The closer is a user; a deleted user leaves the closing row intact."""
    foreign_keys = _foreign_keys("period_closings", "closed_by")
    assert len(foreign_keys) == 1
    assert foreign_keys[0].column.table.name == "users"
    assert foreign_keys[0].ondelete == "SET NULL"


def test_snapshot_foreign_keys() -> None:
    """A snapshot hangs off the group (cascade) and a company (restrict)."""
    group_fk = _foreign_keys("consolidation_snapshots", "group_id")
    assert len(group_fk) == 1
    assert group_fk[0].column.table.name == "reporting_groups"
    assert group_fk[0].ondelete == "CASCADE"

    entity_fk = _foreign_keys("consolidation_snapshots", "entity_id")
    assert len(entity_fk) == 1
    assert entity_fk[0].column.table.name == "companies"
    assert entity_fk[0].ondelete == "RESTRICT"


def test_goodwill_hangs_off_its_acquisition() -> None:
    """Deleting the acquisition removes its goodwill."""
    foreign_keys = _foreign_keys("goodwills", "acquisition_id")
    assert len(foreign_keys) == 1
    assert foreign_keys[0].column.table.name == "acquisitions"
    assert foreign_keys[0].ondelete == "CASCADE"


# ----------------------------------------------------------------------
# Negative cases: the schema rejects the invalid row
# ----------------------------------------------------------------------
def test_period_closing_scope_type_is_limited() -> None:
    """A closing is either per entity or per group, nothing else."""
    assert _check(
        "period_closings", "ck_period_closing_scope_type"
    ) == "scope_type IN ('ENTITY', 'GROUP')"


def test_period_closing_period_format_is_enforced() -> None:
    """``2026-3`` is not a period; the column is ``YYYY-MM``."""
    assert _check(
        "period_closings", "ck_period_closing_period_format"
    ) == "period ~ '^[0-9]{4}-(0[1-9]|1[0-2])$'"


def test_snapshot_effective_pct_is_a_percentage() -> None:
    """Ownership cannot be zero or above 100."""
    assert _check(
        "consolidation_snapshots", "ck_consolidation_snapshot_effective_pct"
    ) == "effective_pct > 0 AND effective_pct <= 100"


def test_acquisition_guards() -> None:
    """An acquisition is between two entities and carries sane amounts."""
    assert _check(
        "acquisitions", "ck_acquisition_entity_pair"
    ) == "acquirer_entity_id <> acquired_entity_id"
    assert _check(
        "acquisitions", "ck_acquisition_ownership_pct"
    ) == "ownership_pct > 0 AND ownership_pct <= 100"
    assert _check("acquisitions", "ck_acquisition_purchase_price") == (
        "purchase_price >= 0"
    )
    assert _check(
        "acquisitions", "ck_acquisition_net_assets_fair_value"
    ) == "net_assets_fair_value >= 0"


def test_goodwill_impairment_cannot_exceed_initial_amount() -> None:
    """An impairment larger than the goodwill would turn it negative."""
    assert _check(
        "goodwills", "ck_goodwill_impairment_within_initial"
    ) == "accumulated_impairment <= initial_amount"
    assert _check("goodwills", "ck_goodwill_initial_amount") == (
        "initial_amount >= 0"
    )
    assert _check(
        "goodwills", "ck_goodwill_accumulated_impairment"
    ) == "accumulated_impairment >= 0"


def test_nci_pct_is_a_percentage() -> None:
    """NCI is the complement of ownership and stays within 0-100."""
    assert _check("nci_calculations", "ck_nci_calculation_pct") == (
        "nci_pct >= 0 AND nci_pct <= 100"
    )


# ----------------------------------------------------------------------
# The guards must reach PostgreSQL, not only the Python class
# ----------------------------------------------------------------------
CHECK_CONSTRAINTS = (
    ("period_closings", "ck_period_closing_scope_type"),
    ("period_closings", "ck_period_closing_period_format"),
    (
        "consolidation_snapshots",
        "ck_consolidation_snapshot_effective_pct",
    ),
    ("acquisitions", "ck_acquisition_entity_pair"),
    ("acquisitions", "ck_acquisition_ownership_pct"),
    ("acquisitions", "ck_acquisition_purchase_price"),
    ("acquisitions", "ck_acquisition_net_assets_fair_value"),
    ("goodwills", "ck_goodwill_initial_amount"),
    ("goodwills", "ck_goodwill_accumulated_impairment"),
    ("goodwills", "ck_goodwill_impairment_within_initial"),
    ("nci_calculations", "ck_nci_calculation_pct"),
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
    assert "closingstatus" in sources
    assert "DROP TYPE IF EXISTS closingstatus" in sources



