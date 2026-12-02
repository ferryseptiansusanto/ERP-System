"""Constraint tests for the reporting-group domain (``model/group.py``).

Pure unit tests: they never open a database connection, exactly like the rest of
``tests/unit`` (see ``tests/conftest.py``). They assert that the four mapped
tables declare the guards required by
``.cline/rules/16-model-group-consolidation.md``:

* ``reporting_groups`` — ``LEGAL`` needs a parent entity, ``MANAGERIAL`` must
  not have one,
* ``ownerships`` — ``direct_pct`` / ``effective_pct`` / ``control_pct`` stay in
  ``(0, 100]``, and the period is never inverted,
* ``group_memberships`` — ``ownership_pct`` stays in ``(0, 100]``, the period is
  never inverted, an entity cannot hold itself, and
  ``(group_id, entity_id, effective_from)`` is unique.

Because the checks are plain SQL text, the PostgreSQL DDL is compiled from the
metadata as well: a constraint that exists on the Python class but would never
reach the database is caught here, which is the exact failure mode a metadata
test can prevent. Enforcing the constraints against real rows
(``IntegrityError``) belongs in ``tests/integration`` because that needs a
PostgreSQL test database.
"""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path

import pytest
from sqlalchemy import CheckConstraint, UniqueConstraint
from sqlalchemy.dialects import postgresql
from sqlalchemy.schema import CreateTable
from sqlalchemy.sql.schema import Table

import model
from model import Base
from model.base import GroupType, LegalForm

#: Tables owned by the group domain, in creation order.
GROUP_TABLES = (
    "reporting_groups",
    "shareholders",
    "ownerships",
    "group_memberships",
)

#: Columns every ``AuditMixin`` table must carry.
AUDIT_COLUMNS = ("id", "is_active", "created_at", "updated_at", "created_by_id")

#: Classes the package barrel must re-export.
GROUP_CLASSES = ("ReportingGroup", "Shareholder", "Ownership", "GroupMembership")


# ----------------------------------------------------------------------
# Helpers
# ----------------------------------------------------------------------
def _table(name: str) -> Table:
    """Return the mapped table ``name``; fail loudly when it is missing."""
    assert name in Base.metadata.tables, (
        f"tabel {name} tidak terdaftar di Base.metadata; apakah model/group.py "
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


def _foreign_key_target(name: str, column_name: str):
    """Return the ``ForeignKey`` declared on ``name.column_name``."""
    matches = [fk for fk in _table(name).foreign_keys if fk.parent.name == column_name]
    assert len(matches) == 1, (
        f"{name}.{column_name} harus punya tepat satu foreign key, "
        f"ditemukan {len(matches)}"
    )
    return matches[0]


def _postgres_ddl(name: str) -> str:
    """Render ``CREATE TABLE`` for PostgreSQL without connecting anywhere."""
    return str(CreateTable(_table(name)).compile(dialect=postgresql.dialect()))


# ----------------------------------------------------------------------
# Happy path: the schema is complete and wired correctly
# ----------------------------------------------------------------------
@pytest.mark.parametrize("name", GROUP_TABLES)
def test_group_table_is_registered_on_the_metadata(name: str) -> None:
    """Every group table reaches ``Base.metadata`` (Alembic depends on it)."""
    assert _table(name).name == name


def test_group_classes_are_exported_from_the_package() -> None:
    """The barrel exposes the classes so ``from model import ...`` works."""
    for class_name in GROUP_CLASSES:
        assert hasattr(model, class_name), f"model tidak mengekspor {class_name}"
        assert class_name in model.__all__, f"{class_name} tidak ada di model.__all__"
    assert model.ReportingGroup.__tablename__ == "reporting_groups"
    assert model.Shareholder.__tablename__ == "shareholders"
    assert model.Ownership.__tablename__ == "ownerships"
    assert model.GroupMembership.__tablename__ == "group_memberships"


@pytest.mark.parametrize("name", GROUP_TABLES)
def test_group_table_carries_the_audit_columns(name: str) -> None:
    """Each table inherits ``AuditMixin`` instead of re-declaring timestamps."""
    table = _table(name)
    missing = [column for column in AUDIT_COLUMNS if column not in table.c]
    assert missing == [], f"{name} kehilangan kolom audit {missing}"


@pytest.mark.parametrize("name", GROUP_TABLES)
def test_group_table_is_not_company_or_branch_scoped(name: str) -> None:
    """A reporting group spans companies, so BranchScopedMixin must not apply."""
    table = _table(name)
    assert "company_id" not in table.c
    assert "branch_id" not in table.c


def test_reporting_group_code_is_unique() -> None:
    """``reporting_groups.code`` is the human key every report refers to."""
    assert _table("reporting_groups").c.code.unique is True


def test_reporting_group_foreign_keys() -> None:
    """The group is anchored on a real company and records its creator."""
    parent_fk = _foreign_key_target("reporting_groups", "parent_entity_id")
    assert parent_fk.column.table.name == "companies"
    assert parent_fk.column.name == "id"
    assert parent_fk.ondelete == "RESTRICT"
    assert _table("reporting_groups").c.parent_entity_id.nullable is True

    creator_fk = _foreign_key_target("reporting_groups", "created_by_id")
    assert creator_fk.column.table.name == "users"
    assert creator_fk.ondelete == "SET NULL"


def test_shareholder_entity_link_is_optional() -> None:
    """An individual shareholder has no company row of its own."""
    entity_fk = _foreign_key_target("shareholders", "entity_id")
    assert entity_fk.column.table.name == "companies"
    assert entity_fk.column.name == "id"
    assert _table("shareholders").c.entity_id.nullable is True


def test_ownership_foreign_keys() -> None:
    """Ownership hangs off a shareholder and points at the owned entity."""
    shareholder_fk = _foreign_key_target("ownerships", "shareholder_id")
    assert shareholder_fk.column.table.name == "shareholders"
    assert shareholder_fk.ondelete == "CASCADE"

    entity_fk = _foreign_key_target("ownerships", "entity_id")
    assert entity_fk.column.table.name == "companies"
    assert entity_fk.ondelete == "RESTRICT"
    assert _table("ownerships").c.entity_id.nullable is False


def test_group_membership_foreign_keys() -> None:
    """Membership belongs to one group, one entity, and one parent entity."""
    group_fk = _foreign_key_target("group_memberships", "group_id")
    assert group_fk.column.table.name == "reporting_groups"
    assert group_fk.ondelete == "CASCADE"

    entity_fk = _foreign_key_target("group_memberships", "entity_id")
    assert entity_fk.column.table.name == "companies"

    parent_fk = _foreign_key_target("group_memberships", "parent_entity_id")
    assert parent_fk.column.table.name == "companies"
    assert parent_fk.ondelete == "RESTRICT"


@pytest.mark.parametrize(
    ("table_name", "column_name"),
    [
        ("ownerships", "direct_pct"),
        ("ownerships", "effective_pct"),
        ("ownerships", "control_pct"),
        ("group_memberships", "ownership_pct"),
    ],
)
def test_percentages_use_numeric_6_3(table_name: str, column_name: str) -> None:
    """Percentages are ``Numeric(6, 3)``; ``float`` is never involved."""
    column = _table(table_name).c[column_name]
    assert column.type.precision == 6
    assert column.type.scale == 3
    assert column.nullable is False


def test_full_ownership_boundary_is_representable() -> None:
    """100 % is a legal value and is exactly representable as ``Decimal``."""
    assert Decimal("100.000") <= Decimal("100")
    assert Decimal("100.000").as_tuple().exponent == -3
    assert (Decimal("100.000") / Decimal("3")).as_tuple().exponent <= -3


def test_defaults_for_boolean_flags() -> None:
    """``has_control`` starts as ``False`` until somebody proves control."""
    assert _table("ownerships").c.has_control.default.arg is False
    assert _table("reporting_groups").c.is_active.default.arg is True


# ----------------------------------------------------------------------
# Edge cases: boundaries and open-ended records stay usable
# ----------------------------------------------------------------------
@pytest.mark.parametrize("table_name", ["ownerships", "group_memberships"])
def test_open_ended_periods_are_allowed(table_name: str) -> None:
    """A NULL ``effective_to`` means "still in force", the normal state."""
    table = _table(table_name)
    assert table.c.effective_from.nullable is False
    assert table.c.effective_to.nullable is True


def test_managerial_group_needs_no_parent_entity() -> None:
    """MANAGERIAL groups are internal views, so the parent stays NULL."""
    sql = _check("reporting_groups", "ck_reporting_group_type_parent")
    assert "group_type = 'MANAGERIAL' AND parent_entity_id IS NULL" in sql
    assert _table("reporting_groups").c.parent_entity_id.nullable is True


def test_group_type_enum_has_exactly_two_values() -> None:
    """Only a legal holding or a managerial view exists (no third state)."""
    assert {member.name for member in GroupType} == {"LEGAL", "MANAGERIAL"}
    assert GroupType.LEGAL.value == "LEGAL"
    assert GroupType.MANAGERIAL.value == "MANAGERIAL"


def test_legal_form_enum_covers_every_legal_form() -> None:
    """``LegalForm`` is the shared list of Indonesian legal forms."""
    assert [member.value for member in LegalForm] == [
        "PT",
        "CV",
        "KOPERASI",
        "YAYASAN",
        "PERUM",
        "PO",
        "FIRMA",
        "LAINNYA",
    ]


# ----------------------------------------------------------------------
# Negative cases: the schema rejects the invalid row
# ----------------------------------------------------------------------
def test_legal_group_without_parent_entity_is_rejected() -> None:
    """A LEGAL group without a holding entity would consolidate nothing."""
    assert _check("reporting_groups", "ck_reporting_group_type_parent") == (
        "(group_type = 'LEGAL' AND parent_entity_id IS NOT NULL) "
        "OR (group_type = 'MANAGERIAL' AND parent_entity_id IS NULL)"
    )


@pytest.mark.parametrize(
    ("table_name", "constraint_name", "column_name"),
    [
        ("ownerships", "ck_ownership_direct_pct", "direct_pct"),
        ("ownerships", "ck_ownership_effective_pct", "effective_pct"),
        ("ownerships", "ck_ownership_control_pct", "control_pct"),
        (
            "group_memberships",
            "ck_group_membership_ownership_pct",
            "ownership_pct",
        ),
    ],
)
def test_zero_percentage_is_rejected(
    table_name: str, constraint_name: str, column_name: str
) -> None:
    """0 % carries no information; the bound is strict on the lower side."""
    sql = _check(table_name, constraint_name)
    assert sql == f"{column_name} > 0 AND {column_name} <= 100"
    assert ">= 0" not in sql


@pytest.mark.parametrize(
    ("table_name", "constraint_name"),
    [
        ("ownerships", "ck_ownership_period"),
        ("group_memberships", "ck_group_membership_period"),
    ],
)
def test_period_cannot_end_before_it_starts(
    table_name: str, constraint_name: str
) -> None:
    """An inverted validity period would hide the record from every query."""
    assert _check(table_name, constraint_name) == (
        "effective_to IS NULL OR effective_to >= effective_from"
    )


def test_entity_cannot_be_its_own_parent() -> None:
    """A direct self-parent would loop every recursive traversal."""
    assert _check("group_memberships", "ck_group_membership_parent_not_self") == (
        "parent_entity_id IS NULL OR parent_entity_id <> entity_id"
    )


def test_duplicate_membership_period_is_rejected() -> None:
    """``(group_id, entity_id, effective_from)`` is the natural key."""
    assert _unique(
        "group_memberships", "uq_group_membership_group_entity_period"
    ) == ("group_id", "entity_id", "effective_from")


def test_duplicate_ownership_period_is_rejected() -> None:
    """A shareholder cannot open two records for one entity on one date."""
    assert _unique(
        "ownerships", "uq_ownership_shareholder_entity_period"
    ) == ("shareholder_id", "entity_id", "effective_from")


# ----------------------------------------------------------------------
# The guards must reach PostgreSQL, not only the Python class
# ----------------------------------------------------------------------
CHECK_CONSTRAINTS = (
    ("reporting_groups", "ck_reporting_group_type_parent"),
    ("ownerships", "ck_ownership_direct_pct"),
    ("ownerships", "ck_ownership_effective_pct"),
    ("ownerships", "ck_ownership_control_pct"),
    ("ownerships", "ck_ownership_period"),
    ("group_memberships", "ck_group_membership_ownership_pct"),
    ("group_memberships", "ck_group_membership_period"),
    ("group_memberships", "ck_group_membership_parent_not_self"),
)


@pytest.mark.parametrize(("table_name", "constraint_name"), CHECK_CONSTRAINTS)
def test_postgres_ddl_emits_every_check_constraint(
    table_name: str, constraint_name: str
) -> None:
    """A constraint that never reaches the DDL protects nothing."""
    ddl = _postgres_ddl(table_name)
    assert f"CONSTRAINT {constraint_name} CHECK" in ddl


def test_group_type_is_a_native_postgres_enum() -> None:
    """``group_type`` is an enum type, not a free-text column."""
    column_type = _table("reporting_groups").c.group_type.type
    assert column_type.name == "grouptype"
    assert list(column_type.enums) == ["LEGAL", "MANAGERIAL"]
    assert "group_type grouptype NOT NULL" in _postgres_ddl("reporting_groups")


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
    """A guard that exists only on the mapped class protects nothing.

    The revision for this domain was written by hand, so renaming a constraint
    in ``model/group.py`` without touching a migration would leave PostgreSQL
    enforcing the old rule.
    """
    sources = _migration_sources()
    missing = [
        constraint.name
        for table_name in GROUP_TABLES
        for constraint in _table(table_name).constraints
        if isinstance(constraint, (CheckConstraint, UniqueConstraint))
        and constraint.name
        and constraint.name not in sources
    ]
    assert missing == [], f"constraint belum ada di migrasi: {missing}"


def test_constraint_names_are_unique_across_the_schema() -> None:
    """PostgreSQL rejects two named CHECK/UNIQUE constraints sharing a name."""
    owner: dict[str, str] = {}
    duplicates: list[str] = []
    for table in Base.metadata.tables.values():
        for constraint in table.constraints:
            if not constraint.name:
                continue
            if not isinstance(constraint, (CheckConstraint, UniqueConstraint)):
                continue
            if constraint.name in owner:
                duplicates.append(
                    f"{constraint.name} ({owner[constraint.name]} vs {table.name})"
                )
            else:
                owner[constraint.name] = table.name
    assert duplicates == [], f"nama constraint duplikat: {duplicates}"


def test_created_by_id_foreign_keys_are_created_explicitly() -> None:
    """``AuditMixin`` defers its FK, so ``CREATE TABLE`` never emits it.

    ``op.create_table`` does not emit the deferred ``ALTER TABLE`` either, so
    each audited table needs its own ``create_foreign_key`` call (revision
    ``0004_group_created_by_fk``). Without it the column exists in PostgreSQL
    without the constraint and ``alembic check`` reports ``add_fk`` forever.
    """
    sources = _migration_sources()
    missing = [
        table
        for table in GROUP_TABLES
        if f"fk_{table}_created_by_id" not in sources
    ]
    assert missing == [], (
        f"{missing} tidak punya create_foreign_key created_by_id eksplisit"
    )




