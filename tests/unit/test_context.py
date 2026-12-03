"""Unit tests for the active company/branch/group context.

Covers the Tahap 3 acceptance criteria of ``11-context-switching.md``:

* a missing context raises ``RuntimeError`` (never an unrestricted scope),
* a user without access to the requested entity/branch raises ``ValueError``,
* switching entity/branch re-filters the operational queries,
* group mode rejects every write,
* every context switch is recorded in ``audit_logs``.

No database connection is opened: look-ups use a tiny in-memory session stub,
query filtering is asserted both on the compiled SQL and on the filters the
real logic layer sends to the session, and the write gate is exercised through
``_mutate``.
"""

from __future__ import annotations

import json
from contextlib import contextmanager
from types import SimpleNamespace
from uuid import uuid4

import pytest
from sqlalchemy import select

from core.access_scope import AccessScope
from core.base_logic import BaseLogic
from core.context import AppContext, context_manager
from model.accounting import JournalEntry
from model.auth import User
from model.company import Branch, Company
from modules.identity.context_service import (
    activate_context,
    load_saved_context,
    record_context_switch,
    resolve_context,
    save_context_preference,
)


# ----------------------------------------------------------------------
# Test doubles
# ----------------------------------------------------------------------
class _EmptyQuery:
    """Query stub whose every filter/join yields "no rows"."""

    def filter(self, *args, **kwargs):
        return self

    def join(self, *args, **kwargs):
        return self

    def options(self, *args, **kwargs):
        return self

    def order_by(self, *args, **kwargs):
        return self

    def first(self):
        return None

    def all(self):
        return []

    def count(self):
        return 0

    def scalar(self):
        return 0


class FakeSession:
    """Minimal stand-in for ``Session`` covering the look-ups context needs."""

    def __init__(self, entities=None):
        self._entities = dict(entities or {})
        self.added = []

    def get(self, model, pk):
        return self._entities.get((model, pk))

    def query(self, *entities):
        return _EmptyQuery()

    def add(self, instance):
        self.added.append(instance)


def _user(**overrides):
    """Build a user object with the attributes the resolver reads."""
    defaults = SimpleNamespace(
        id=uuid4(),
        is_active=True,
        is_superadmin=False,
        is_superuser=False,
        role_id=None,
    )
    for key, value in overrides.items():
        setattr(defaults, key, value)
    return defaults


class _DummyLogic(BaseLogic):
    """Logic without module rules, used to exercise the scope contract."""

    module_id = "sales_invoice"


class _DummyState:
    error_message = ""
    success_message = ""


# ----------------------------------------------------------------------
# Missing context -> RuntimeError
# ----------------------------------------------------------------------
def test_get_without_context_raises_runtime_error():
    assert context_manager.is_initialized() is False
    with pytest.raises(RuntimeError):
        context_manager.get()


def test_logic_without_scope_raises_runtime_error():
    logic = _DummyLogic(state=_DummyState(), on_change=lambda: None)
    assert logic.has_scope() is False
    with pytest.raises(RuntimeError):
        _ = logic.scope


def test_logic_resolves_scope_from_the_published_context():
    branch_id = uuid4()
    context_manager.set(AppContext(entity_id=uuid4(), branch_id=branch_id))
    logic = _DummyLogic(state=_DummyState(), on_change=lambda: None)
    assert logic.scope.branch_id == branch_id
    # The resolved scope is cached for the next query.
    assert logic.has_scope() is True


def test_injected_scope_wins_over_the_context():
    injected = AccessScope.for_company(uuid4())
    context_manager.set(AppContext(entity_id=uuid4(), is_consolidated=True))
    logic = _DummyLogic(state=_DummyState(), on_change=lambda: None, scope=injected)
    assert logic.scope is injected


# ----------------------------------------------------------------------
# resolve_context: access validation
# ----------------------------------------------------------------------
def test_resolve_context_unknown_user_raises_value_error():
    session = FakeSession()
    with pytest.raises(ValueError):
        resolve_context(session, uuid4(), entity_id=uuid4())


def test_resolve_context_without_user_id_raises_value_error():
    with pytest.raises(ValueError):
        resolve_context(FakeSession(), None)


def test_resolve_context_requires_company_membership():
    user = _user()
    company_id = uuid4()
    session = FakeSession(
        {
            (User, user.id): user,
            (Company, company_id): SimpleNamespace(id=company_id),
        }
    )
    # No assignment / company-access row exists, so membership is denied.
    with pytest.raises(ValueError):
        resolve_context(session, user.id, entity_id=company_id)


def test_resolve_context_rejects_branch_of_another_company():
    user = _user(is_superadmin=True)
    company_id = uuid4()
    branch = SimpleNamespace(id=uuid4(), company_id=uuid4())
    session = FakeSession(
        {
            (User, user.id): user,
            (Company, company_id): SimpleNamespace(id=company_id),
            (Branch, branch.id): branch,
        }
    )
    with pytest.raises(ValueError):
        resolve_context(session, user.id, entity_id=company_id, branch_id=branch.id)


def test_resolve_context_for_superadmin_returns_permissions():
    user = _user(is_superadmin=True)
    company_id = uuid4()
    branch = SimpleNamespace(id=uuid4(), company_id=company_id)
    session = FakeSession(
        {
            (User, user.id): user,
            (Company, company_id): SimpleNamespace(id=company_id),
            (Branch, branch.id): branch,
        }
    )
    context = resolve_context(
        session, user.id, entity_id=company_id, branch_id=branch.id
    )
    assert context.entity_id == company_id
    assert context.branch_id == branch.id
    assert context.is_branch_mode() is True
    assert context.permissions is not None
    assert context.permissions.is_superadmin is True


def test_resolve_context_group_requires_holding_access():
    user = _user()
    session = FakeSession({(User, user.id): user})
    with pytest.raises(ValueError):
        resolve_context(session, user.id, group_id=uuid4())


# ----------------------------------------------------------------------
# Switching entity/branch re-filters the operational queries
# ----------------------------------------------------------------------
def _filtered_values(context: AppContext) -> set[str]:
    stmt = context.to_scope().apply(select(JournalEntry), JournalEntry)
    return {str(value) for value in stmt.compile().params.values()}


def test_switch_entity_filters_queries_by_company():
    entity_a, entity_b = uuid4(), uuid4()
    scope_a = AppContext(entity_id=entity_a).to_scope()
    scope_b = AppContext(entity_id=entity_b).to_scope()

    stmt_a = scope_a.apply(select(JournalEntry), JournalEntry)
    stmt_b = scope_b.apply(select(JournalEntry), JournalEntry)

    assert str(entity_a) in {str(value) for value in stmt_a.compile().params.values()}
    assert str(entity_b) in {str(value) for value in stmt_b.compile().params.values()}
    assert "company_id" in str(stmt_a)
    assert scope_a.branch_id is None


def test_switch_branch_filters_queries_by_company_and_branch():
    entity_id, branch_id = uuid4(), uuid4()
    context = AppContext(entity_id=entity_id, branch_id=branch_id)

    assert context.is_branch_mode() is True
    assert _filtered_values(context) == {str(entity_id), str(branch_id)}
    stmt = context.to_scope().apply(select(JournalEntry), JournalEntry)
    assert "branch_id" in str(stmt)


def test_no_location_scope_matches_nothing():
    scope = AppContext().to_scope()
    assert scope.is_unrestricted is False
    stmt = scope.apply(select(JournalEntry), JournalEntry)
    assert "false" in str(stmt).lower()


# ----------------------------------------------------------------------
# Switching context re-filters the queries the real logic sends
# ----------------------------------------------------------------------
class _RecordingQuery:
    """Query stub that records the filters applied through ``scope.apply``."""

    def __init__(self) -> None:
        self.filters: list[object] = []

    def options(self, *args, **kwargs):
        return self

    def filter(self, *args, **kwargs):
        self.filters.extend(args)
        return self

    def order_by(self, *args, **kwargs):
        return self

    def all(self):
        return []

    def first(self):
        return None


class RecordingSession:
    """Session stub that captures every query the logic builds."""

    def __init__(self) -> None:
        self.queries: list[_RecordingQuery] = []

    def query(self, *entities):
        query = _RecordingQuery()
        self.queries.append(query)
        return query

    def get(self, model, pk):
        return None

    def reset(self) -> None:
        self.queries.clear()

    def filter_values(self) -> set[str]:
        """Literal values used by the recorded filters (e.g. the company id)."""
        values: set[str] = set()
        for query in self.queries:
            for expression in query.filters:
                value = getattr(getattr(expression, "right", None), "value", None)
                if value is not None:
                    values.add(str(value))
            for expression in query.filters:
                value = getattr(getattr(expression, "left", None), "value", None)
                if value is not None:
                    values.add(str(value))
        return values


@contextmanager
def _recording_session(session: RecordingSession):
    yield session


def _invoice_logic(monkeypatch, session: RecordingSession, **kwargs):
    """Build an InvoiceLogic wired to the recording session."""
    from modules.sales.invoice import invoice_logic
    from modules.sales.invoice.invoice_state import InvoiceState

    monkeypatch.setattr(
        invoice_logic, "get_db_session", lambda: _recording_session(session)
    )
    return invoice_logic.InvoiceLogic(
        state=InvoiceState(), on_change=lambda: None, **kwargs
    )


def test_entity_switch_refilters_a_cached_logic(monkeypatch):
    """The shell re-points cached modules; their next query follows the switch."""
    session = RecordingSession()
    entity_a, entity_b = uuid4(), uuid4()

    context_manager.set(AppContext(entity_id=entity_a))
    logic = _invoice_logic(monkeypatch, session)
    logic.refresh()
    assert str(entity_a) in session.filter_values()

    # User picks another company in the header switcher.
    context_manager.set(AppContext(entity_id=entity_b))
    logic.scope = context_manager.get().to_scope()
    session.reset()
    logic.refresh()

    assert str(entity_b) in session.filter_values()
    assert str(entity_a) not in session.filter_values()


def test_branch_switch_refilters_a_cached_logic(monkeypatch):
    session = RecordingSession()
    entity_id = uuid4()
    branch_a, branch_b = uuid4(), uuid4()

    context_manager.set(AppContext(entity_id=entity_id, branch_id=branch_a))
    logic = _invoice_logic(monkeypatch, session)
    logic.refresh()
    assert {str(entity_id), str(branch_a)} <= session.filter_values()

    context_manager.set(AppContext(entity_id=entity_id, branch_id=branch_b))
    logic.scope = context_manager.get().to_scope()
    session.reset()
    logic.refresh()

    values = session.filter_values()
    assert str(branch_b) in values
    assert str(branch_a) not in values


def test_new_logic_resolves_the_scope_from_the_published_context(monkeypatch):
    """A module opened after the switch picks the new scope without injection."""
    session = RecordingSession()
    entity_id = uuid4()

    context_manager.set(AppContext(entity_id=entity_id))
    logic = _invoice_logic(monkeypatch, session)
    logic.refresh()

    assert logic.has_scope() is True
    assert logic.scope.company_id == entity_id
    assert str(entity_id) in session.filter_values()


# ----------------------------------------------------------------------
# Group mode is read-only
# ----------------------------------------------------------------------
def test_group_mode_scope_is_read_only():
    context = AppContext(is_consolidated=True)

    assert context.is_group_mode() is True
    assert context.is_branch_mode() is False
    scope = context.to_scope()
    assert scope.is_group_mode is True
    with pytest.raises(ValueError):
        scope.require_writable("menyimpan data")


def test_explicit_group_id_is_group_mode():
    context = AppContext(group_id=uuid4())
    assert context.is_group_mode() is True
    assert context.to_scope().is_group_mode is True


def test_company_consolidated_scope_stays_writable():
    scope = AccessScope.for_company(uuid4())
    assert scope.is_group_mode is False
    # Company master data (e.g. a new warehouse) is still allowed here.
    scope.require_writable("menyimpan gudang")
    scope.require_company("menyimpan gudang")


def test_branch_scope_is_writable():
    scope = AccessScope.for_branch(uuid4(), uuid4())
    scope.require_writable("menyimpan invoice")
    scope.require_branch("menyimpan invoice")


def test_matches_company_for_company_level_rows():
    company_id = uuid4()
    other_company = uuid4()

    branch_scope = AccessScope.for_branch(company_id, uuid4())
    assert branch_scope.matches_company(company_id) is True
    assert branch_scope.matches_company(other_company) is False

    # A consolidated group view sees every company.
    assert AccessScope.for_all_companies().matches_company(other_company) is True
    # A missing location must not match anything.
    assert AccessScope.deny_all().matches_company(company_id) is False
    # Unrestricted (scripts/tests) keeps the legacy behaviour.
    assert AccessScope.unresolved().matches_company(other_company) is True


def test_group_mode_rejects_stock_move_creation():
    from modules.inventory.stock_move.stock_move_logic import StockMoveLogic
    from modules.inventory.stock_move.stock_move_state import StockMoveState

    logic = StockMoveLogic(
        state=StockMoveState(),
        on_change=lambda: None,
        scope=AppContext(is_consolidated=True).to_scope(),
    )
    logic.refresh = lambda: None

    logic.create_move(
        code="SM-GROUP",
        move_type="IN",
        warehouse_id=uuid4(),
        destination_warehouse_id=None,
        reference="",
        note="",
        lines=[(uuid4(), "1")],
    )

    assert "Mode grup" in logic.state.error_message
    assert logic.state.success_message == ""


def test_group_mode_rejects_invoice_creation():
    """A write through the real logic wrapper must fail before any query."""
    from modules.sales.invoice.invoice_logic import InvoiceLogic
    from modules.sales.invoice.invoice_state import InvoiceState

    logic = InvoiceLogic(
        state=InvoiceState(),
        on_change=lambda: None,
        scope=AppContext(is_consolidated=True).to_scope(),
    )
    # The write is rejected before the session is opened; stub the reload so the
    # test never touches the database.
    logic.refresh = lambda: None

    logic.create_invoice(
        code="INV-GROUP",
        invoice_date="2026-01-01",
        due_date="",
        customer_id=uuid4(),
        note="",
        lines=[(uuid4(), "barang", "1", "1000")],
    )

    assert "Mode grup" in logic.state.error_message
    assert logic.state.success_message == ""


# ----------------------------------------------------------------------
# Context switches are audited
# ----------------------------------------------------------------------
def test_context_switch_is_audited():
    session = FakeSession()
    user_id = uuid4()
    entity_id = uuid4()
    previous = AppContext(user_id=user_id, entity_id=uuid4())
    current = AppContext(user_id=user_id, entity_id=entity_id)

    record_context_switch(previous, current, session=session)

    assert len(session.added) == 1
    entry = session.added[0]
    assert entry.table_name == "user_context"
    assert entry.action == "SWITCH"
    assert entry.record_id == entity_id
    assert entry.user_id == user_id
    assert str(entity_id) in entry.new_values
    assert entry.old_values is not None


def test_same_location_is_not_audited():
    session = FakeSession()
    user_id, entity_id = uuid4(), uuid4()
    previous = AppContext(user_id=user_id, entity_id=entity_id)
    current = AppContext(user_id=user_id, entity_id=entity_id)

    record_context_switch(previous, current, session=session)

    assert session.added == []


def test_first_context_is_audited():
    session = FakeSession()
    current = AppContext(user_id=uuid4(), branch_id=uuid4())

    record_context_switch(None, current, session=session)

    assert len(session.added) == 1
    assert session.added[0].old_values is None


def test_entity_to_branch_switch_records_from_and_to():
    session = FakeSession()
    user_id = uuid4()
    entity_id, branch_id = uuid4(), uuid4()
    previous = AppContext(user_id=user_id, entity_id=entity_id)
    current = AppContext(user_id=user_id, entity_id=entity_id, branch_id=branch_id)

    record_context_switch(previous, current, session=session)

    entry = session.added[0]
    old = json.loads(entry.old_values)
    new = json.loads(entry.new_values)
    assert old["mode"] == "ENTITY"
    assert old["branch_id"] is None
    assert new["mode"] == "BRANCH"
    assert new["entity_id"] == str(entity_id)
    assert new["branch_id"] == str(branch_id)
    assert new["user_id"] == str(user_id)
    # The audit row points at the entity the switch landed in.
    assert entry.record_id == entity_id
    assert entry.table_name == "user_context"
    assert entry.action == "SWITCH"


def test_audit_records_the_reason():
    session = FakeSession()
    current = AppContext(user_id=uuid4(), branch_id=uuid4())

    record_context_switch(None, current, session=session, reason="login")

    assert json.loads(session.added[0].new_values)["reason"] == "login"


def test_activate_context_publishes_and_audits_once(monkeypatch):
    recorded = []
    monkeypatch.setattr(
        "modules.identity.context_service.record_context_switch",
        lambda previous, current, session=None, reason="switch": recorded.append(
            (previous, current, reason)
        ),
    )
    first = AppContext(user_id=uuid4(), branch_id=uuid4())
    second = AppContext(user_id=first.user_id, branch_id=uuid4())

    activate_context(first, reason="login")
    assert context_manager.get() is first
    activate_context(second, reason="location_change")

    assert [entry[2] for entry in recorded] == ["login", "location_change"]
    assert recorded[1][0] is first
    assert recorded[1][1] is second


def test_audit_failure_does_not_break_the_publishing():
    class FailingSession(FakeSession):
        def add(self, instance):
            raise RuntimeError("audit table unreachable")

    current = AppContext(user_id=uuid4(), branch_id=uuid4())

    # Must not raise: switching location keeps working without the audit row.
    record_context_switch(None, current, session=FailingSession())


# ----------------------------------------------------------------------
# Saved preference (user_context_preferences)
# ----------------------------------------------------------------------
def test_save_context_preference_inserts_one_row():
    session = FakeSession()
    context = AppContext(user_id=uuid4(), entity_id=uuid4(), branch_id=uuid4())

    save_context_preference(session, context)

    assert len(session.added) == 1
    preference = session.added[0]
    assert preference.user_id == context.user_id
    assert preference.entity_id == context.entity_id
    assert preference.branch_id == context.branch_id


def test_load_saved_context_without_row_returns_none():
    assert load_saved_context(FakeSession(), uuid4()) is None


def test_from_location_reads_the_selected_option():
    entity_id, branch_id = uuid4(), uuid4()
    option = SimpleNamespace(
        company_id=entity_id, branch_id=branch_id, is_consolidated=False
    )

    context = AppContext.from_location(option, user_id=uuid4())

    assert context.entity_id == entity_id
    assert context.branch_id == branch_id
    assert context.to_scope().branch_id == branch_id


def test_from_location_without_option_denies_everything():
    context = AppContext.from_location(None)
    assert context.has_location is False
    assert context.to_scope().is_unrestricted is False
    assert "Tanpa lokasi" == context.describe()
