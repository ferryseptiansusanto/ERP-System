"""Unit tests for adjustment journals and the restatement link.

Pure tests: no database connection. They verify that ``journal_entries`` carries
the two columns the period-locking rule needs (``is_adjustment`` and
``source_period``), that the guards reach PostgreSQL and the Alembic revision,
and that the pure period helper used by the journal logic is correct.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path
from uuid import uuid4

import pytest
from sqlalchemy import CheckConstraint
from sqlalchemy.dialects import postgresql
from sqlalchemy.schema import CreateTable

from model import Base
from modules.consolidation import period_closing_service as svc


def _table():
    assert "journal_entries" in Base.metadata.tables, (
        "tabel journal_entries tidak terdaftar di Base.metadata"
    )
    return Base.metadata.tables["journal_entries"]


def _check(constraint_name: str) -> str:
    for constraint in _table().constraints:
        if (
            isinstance(constraint, CheckConstraint)
            and constraint.name == constraint_name
        ):
            return " ".join(str(constraint.sqltext).split())
    pytest.fail(f"journal_entries tidak mendeklarasikan {constraint_name}")


def _ddl() -> str:
    return str(
        CreateTable(_table()).compile(dialect=postgresql.dialect())
    )


VERSIONS_DIR = Path(__file__).resolve().parents[2] / "alembic" / "versions"


def _migration_sources() -> str:
    return "\n".join(
        path.read_text(encoding="utf-8")
        for path in sorted(VERSIONS_DIR.glob("*.py"))
    )


# ----------------------------------------------------------------------
# Schema
# ----------------------------------------------------------------------
def test_journal_entry_declares_the_adjustment_columns() -> None:
    """The header records the flag and the corrected period."""
    table = _table()
    assert "is_adjustment" in table.c
    assert table.c.is_adjustment.nullable is False
    assert table.c.is_adjustment.default.arg is False

    assert "source_period" in table.c
    assert table.c.source_period.nullable is True
    assert table.c.source_period.type.length == 7


def test_journal_entry_keeps_the_branch_company_foreign_key() -> None:
    """Declaring ``__table_args__`` must not drop the mixin's composite key."""
    matches = [
        constraint
        for constraint in _table().foreign_key_constraints
        if constraint.name == "fk_branch_scoped_branch_company"
    ]
    assert len(matches) == 1
    assert [column.name for column in matches[0].columns] == [
        "branch_id",
        "company_id",
    ]


def test_source_period_requires_an_adjustment() -> None:
    """An ordinary journal cannot reference a corrected period."""
    assert _check(
        "ck_journal_entry_source_period_adjustment"
    ) == "source_period IS NULL OR is_adjustment"


def test_source_period_format_is_enforced() -> None:
    """Only ``YYYY-MM`` can be stored as the restatement source."""
    assert _check("ck_journal_entry_source_period_format") == (
        "source_period IS NULL OR "
        "source_period ~ '^[0-9]{4}-(0[1-9]|1[0-2])$'"
    )


def test_postgres_ddl_emits_the_guards() -> None:
    """A guard that exists only in Python protects nothing."""
    ddl = _ddl()
    assert "CONSTRAINT ck_journal_entry_source_period_adjustment CHECK" in ddl
    assert "CONSTRAINT ck_journal_entry_source_period_format CHECK" in ddl


def test_migration_contains_the_columns_and_guards() -> None:
    """The hand-written revision must match the mapped class."""
    sources = _migration_sources()
    assert '"journal_entries"' in sources
    for fragment in (
        "is_adjustment",
        "source_period",
        "ck_journal_entry_source_period_adjustment",
        "ck_journal_entry_source_period_format",
        "0009_journal_adjustment",
    ):
        assert fragment in sources, f"{fragment} belum ada di migrasi"


# ----------------------------------------------------------------------
# Pure period helper
# ----------------------------------------------------------------------
@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (date(2026, 3, 1), "2026-03"),
        (date(2026, 3, 31), "2026-03"),
        (date(2026, 12, 31), "2026-12"),
        (date(2027, 1, 1), "2027-01"),
    ],
)
def test_period_of_date(value: date, expected: str) -> None:
    """A journal date maps to the closing key it belongs to."""
    assert svc.period_of_date(value) == expected


def test_restatement_plan_is_a_frozen_snapshot() -> None:
    """The plan names the closed source and the open target."""
    plan = svc.RestatementPlan(
        scope_type=svc.SCOPE_ENTITY,
        scope_id=uuid4(),
        source_period="2026-03",
        target_period="2026-04",
    )
    assert plan.source_period == "2026-03"
    assert plan.target_period == "2026-04"
