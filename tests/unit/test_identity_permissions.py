"""Permission-resolution contract tests: pure core + identity service.

Two layers are covered here, without a database connection:

* ``core.permissions`` is the *pure* algebra. It must not import ``model`` nor
  ``sqlalchemy``, because ``core`` may not depend on the persistence layer
  (``10-architecture.md``, Import direction). The check runs in a subprocess so
  the assertion is not polluted by modules other tests already imported.
* ``modules.identity.identity_service`` holds the database-backed resolution.
  Its functions are stateless, take the ``Session`` from the caller, and never
  open one themselves (``20-database.md``). The deny-all paths are exercised
  with ``session=None`` to prove they never touch the database.

Business rules asserted: ``DENY_PRECEDENCE``, deny-by-default for an empty
grant set, and ``EffectivePermissions.allows_action`` building
``module.action`` codes.
"""

from __future__ import annotations

import inspect
import subprocess
import sys
from pathlib import Path
from uuid import uuid4

from core import permissions as core_permissions
from core.permissions import (
    DENY_PRECEDENCE,
    EffectivePermissions,
    combine_permissions,
)
from modules.identity import identity_service

ROOT = Path(__file__).resolve().parents[2]


# ----------------------------------------------------------------------
# Helpers
# ----------------------------------------------------------------------
def _run_isolated(source: str) -> str:
    """Run ``source`` in a fresh interpreter rooted at the project."""
    completed = subprocess.run(
        [sys.executable, "-c", source],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert completed.returncode == 0, completed.stderr
    return completed.stdout.strip()


# ----------------------------------------------------------------------
# Layer rule: core must not import model / sqlalchemy
# ----------------------------------------------------------------------
def test_importing_core_permissions_does_not_load_model() -> None:
    """``import core.permissions`` leaves ``model.*`` out of ``sys.modules``."""
    loaded = _run_isolated(
        "import sys\n"
        "import core.permissions\n"
        "names = [m for m in sys.modules if m == 'model' or m.startswith('model.')]\n"
        "print(','.join(sorted(names)))\n"
    )
    assert loaded == ""


def test_importing_core_permissions_does_not_load_sqlalchemy() -> None:
    """The pure module must not pull the ORM in either."""
    loaded = _run_isolated(
        "import sys\n"
        "import core.permissions\n"
        "print(','.join(m for m in sys.modules if m.startswith('sqlalchemy')))\n"
    )
    assert loaded == ""


def test_core_permissions_source_has_no_database_dependency() -> None:
    """Static guard: no ORM import, no session helper, no old façade."""
    source = inspect.getsource(core_permissions)
    assert "import sqlalchemy" not in source
    assert "from sqlalchemy" not in source
    assert "from model" not in source
    assert "model.models" not in source
    assert "get_db_session" not in source


def test_combine_permissions_has_no_session_parameter() -> None:
    """The pure combiner never accepts a ``Session``."""
    parameters = inspect.signature(combine_permissions).parameters
    assert "session" not in parameters


# ----------------------------------------------------------------------
# Precedence rules
# ----------------------------------------------------------------------
def test_deny_precedence_is_enabled() -> None:
    """A direct DENY beats a role grant (``DENY_PRECEDENCE``)."""
    assert DENY_PRECEDENCE is True


def test_deny_wins_over_role_grant() -> None:
    """The same code granted by a role and denied directly stays denied."""
    result = combine_permissions(
        role_codes=["sales_invoice.view", "sales_invoice.create"],
        deny_codes=["sales_invoice.create"],
    )
    assert result.allows("sales_invoice.view") is True
    assert result.allows("sales_invoice.create") is False
    assert result.granted == frozenset({"sales_invoice.view"})
    assert result.denied == frozenset({"sales_invoice.create"})


def test_allow_override_adds_a_permission() -> None:
    """A direct ALLOW grants what the roles do not provide."""
    result = combine_permissions(
        role_codes=["stock_card.view"],
        allow_codes=["stock_card.update"],
    )
    assert result.allows("stock_card.view") is True
    assert result.allows("stock_card.update") is True
    assert result.granted == frozenset({"stock_card.view", "stock_card.update"})
    assert result.denied == frozenset()


def test_deny_beats_allow_for_the_same_code() -> None:
    """An ALLOW and a DENY of the same code ends denied."""
    result = combine_permissions(
        allow_codes=["journal.create"],
        deny_codes=["journal.create"],
    )
    assert result.allows("journal.create") is False
    assert result.granted == frozenset()
    assert bool(result) is False


def test_empty_grants_deny_by_default() -> None:
    """No role, no allow, no deny means no access at all."""
    result = combine_permissions()
    assert result.granted == frozenset()
    assert result.denied == frozenset()
    assert result.role_codes == frozenset()
    assert result.allows("sales_invoice.view") is False
    assert result.modules_with("view") == set()
    assert bool(result) is False


def test_blank_codes_are_dropped() -> None:
    """Empty strings from a sloppy query must not grant anything."""
    result = combine_permissions(role_codes=["", "sales_invoice.view"])
    assert result.role_codes == frozenset({"sales_invoice.view"})
    assert result.allows("") is False


def test_role_codes_are_reported_separately_from_grants() -> None:
    """``role_codes`` keeps the raw role grants for the permission matrix UI."""
    result = combine_permissions(
        role_codes=["role_manager.view"],
        allow_codes=["role_manager.update"],
        deny_codes=["role_manager.delete"],
    )
    assert result.role_codes == frozenset({"role_manager.view"})
    assert result.granted == frozenset({"role_manager.view", "role_manager.update"})


def test_context_ids_are_carried_into_the_result() -> None:
    """The resolved set remembers whose permissions it describes."""
    user_id, company_id, branch_id = uuid4(), uuid4(), uuid4()
    result = combine_permissions(
        role_codes=["sales_invoice.view"],
        user_id=user_id,
        company_id=company_id,
        branch_id=branch_id,
    )
    assert result.user_id == user_id
    assert result.company_id == company_id
    assert result.branch_id == branch_id
    assert result.is_superadmin is False
    assert result.is_holding_admin is False


def test_superadmin_allows_every_code() -> None:
    """A superadmin is not limited by the grant set."""
    result = combine_permissions(is_superadmin=True)
    assert result.allows("anything.at_all") is True
    assert result.allows_action("sales_invoice", "delete") is True
    assert bool(result) is True
    assert "sales_invoice" in result.modules_with("view")


# ----------------------------------------------------------------------
# EffectivePermissions.allows_action
# ----------------------------------------------------------------------
def test_allows_action_builds_module_action_code() -> None:
    """``allows_action`` asks for ``module.action``, not a bare action."""
    result = combine_permissions(role_codes=["sales_invoice.view"])
    assert result.allows_action("sales_invoice", "view") is True
    assert result.allows_action("sales_invoice", "create") is False
    assert result.allows("sales_invoice.view") is True


def test_allows_action_respects_a_deny_override() -> None:
    """A denied ``module.action`` code is refused even though the role has it."""
    result = combine_permissions(
        role_codes=["sales_invoice.view"],
        deny_codes=["sales_invoice.view"],
    )
    assert result.allows_action("sales_invoice", "view") is False
    assert result.allows_action("sales_invoice", "update") is False


def test_allows_any_and_all_follow_the_same_rules() -> None:
    """The collection helpers aggregate the per-code decision."""
    result = combine_permissions(
        role_codes=["sales_invoice.view", "sales_invoice.create"],
        deny_codes=["sales_invoice.create"],
    )
    assert result.allows_any(["sales_invoice.view", "sales_invoice.delete"]) is True
    assert result.allows_any(["sales_invoice.delete"]) is False
    assert result.allows_all(["sales_invoice.view", "sales_invoice.create"]) is False
    assert result.allows_all(["sales_invoice.view"]) is True


def test_modules_with_reports_only_granted_modules() -> None:
    """A denied code never shows up as an allowed module."""
    result = combine_permissions(
        role_codes=["sales_invoice.view", "stock_card.view", "journal.create"],
        deny_codes=["stock_card.view"],
    )
    assert result.modules_with("view") == {"sales_invoice"}
    assert result.modules_with("create") == {"journal"}


# ----------------------------------------------------------------------
# Identity service contract (stateless, no session of its own)
# ----------------------------------------------------------------------
def test_service_exposes_plain_module_level_functions() -> None:
    """No Repository class, no object state: module-level callables only."""
    for name in (
        "resolve_permissions",
        "user_can_access_company",
        "user_can_access_branch",
        "user_can_access_group",
    ):
        assert inspect.isfunction(getattr(identity_service, name)), name


def test_service_functions_receive_the_session_first() -> None:
    """The caller owns the transaction; the service only borrows the session."""
    for name in (
        "resolve_permissions",
        "user_can_access_company",
        "user_can_access_branch",
        "user_can_access_group",
    ):
        parameters = list(
            inspect.signature(getattr(identity_service, name)).parameters
        )
        assert parameters[0] == "session", name


def test_service_never_opens_its_own_session() -> None:
    """One action = one session: the service must not manage the session."""
    source = inspect.getsource(identity_service)
    assert "get_db_session" not in source
    assert "session.commit()" not in source
    assert "session.rollback()" not in source
    assert "session.close()" not in source


def test_resolve_permissions_without_user_needs_no_database() -> None:
    """``user_id=None`` is deny-all and returns before any query."""
    result = identity_service.resolve_permissions(None, None)
    assert isinstance(result, EffectivePermissions)
    assert result.user_id is None
    assert result.granted == frozenset()
    assert bool(result) is False


def test_access_checks_without_ids_need_no_database() -> None:
    """Missing ids are denied up front, so no session is required."""
    # ``session=None`` proves the guard runs before any query is issued.
    assert identity_service.user_can_access_company(None, None, uuid4()) is False
    assert identity_service.user_can_access_company(None, uuid4(), None) is False
    assert identity_service.user_can_access_branch(None, None, uuid4()) is False
    assert identity_service.user_can_access_branch(None, uuid4(), None) is False
    assert identity_service.user_can_access_group(None, None, uuid4()) is False
    assert identity_service.user_can_access_group(None, uuid4(), None) is False


def test_resolve_permissions_returns_the_pure_snapshot() -> None:
    """The service returns the frozen dataclass, never an ORM object."""
    company_id = uuid4()
    result = identity_service.resolve_permissions(None, None, company_id=company_id)
    assert isinstance(result, EffectivePermissions)
    assert result.company_id == company_id
    assert result.allows_action("sales_invoice", "view") is False
