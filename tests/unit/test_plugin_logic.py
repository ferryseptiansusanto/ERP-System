"""Plugin Manager logic: install/uninstall are volatile in-memory flags.

The V2 contract verified here:

* ``install_plugin`` / ``uninstall_plugin`` share one handler — permission
  check → catalogue lookup → mutate the in-memory set → ``refresh()``,
* a rejected request (``ValueError``) is written to ``state.error_message``
  instead of raising, and ``refresh()`` still runs so the list never goes
  stale,
* the flag is volatile: it lives in this process only, another ``PluginLogic``
  instance does not see it, and :data:`PLUGIN_CATALOG` is never mutated
  (no table, no migration, no session).
"""

from __future__ import annotations

import ast
from pathlib import Path
from typing import Iterator, List, Optional, Set

import pytest

from core.context import context_manager
from core.permissions import EffectivePermissions
from modules.plugin_manager.plugin_manager_logic import PLUGIN_CATALOG, PluginLogic
from modules.plugin_manager.plugin_manager_state import PluginState

PROJECT_ROOT = Path(__file__).resolve().parents[2]
LOGIC_PATH = (
    PROJECT_ROOT / "modules" / "plugin_manager" / "plugin_manager_logic.py"
)

#: Grant that allows toggling plugins (``plugin_manager.update``).
CAN_UPDATE = EffectivePermissions(granted=frozenset({"plugin_manager.update"}))
#: Grant that only allows listing plugins.
CAN_VIEW_ONLY = EffectivePermissions(granted=frozenset({"plugin_manager.view"}))

UNKNOWN_ID_MESSAGE = "Modul tidak ditemukan."
DENIED_MESSAGE = "Anda tidak memiliki izin mengubah data pada modul ini."


@pytest.fixture(autouse=True)
def isolated_context() -> Iterator[None]:
    """Run every test without a published context.

    ``BaseLogic.can`` refuses writes in group mode, so a context published by
    another test would leak into the permission assertions here.
    """
    previous = context_manager.peek()
    context_manager.clear()
    try:
        yield
    finally:
        if previous is None:
            context_manager.clear()
        else:
            context_manager.set(previous)


def make_logic(
    permissions: Optional[EffectivePermissions] = None,
    refreshed: Optional[List[int]] = None,
) -> PluginLogic:
    """Build the logic with optional permissions and a ``refresh`` spy."""
    calls = refreshed if refreshed is not None else []

    def on_change() -> None:
        calls.append(1)

    return PluginLogic(PluginState(), on_change=on_change, permissions=permissions)


def installed_ids(logic: PluginLogic) -> Set[str]:
    """Ids the state currently renders as installed."""
    return {plugin.id for plugin in logic.state.plugins if plugin.is_installed}


# ----------------------------------------------------------------------
# Projection
# ----------------------------------------------------------------------
def test_refresh_projects_the_catalogue_with_the_declared_defaults() -> None:
    calls: List[int] = []
    logic = make_logic(refreshed=calls)
    assert calls == [], "the constructor has no view to notify yet"

    logic.refresh()

    assert [plugin.id for plugin in logic.state.plugins] == [
        plugin.id for plugin in PLUGIN_CATALOG
    ]
    defaults = {plugin.id for plugin in PLUGIN_CATALOG if plugin.is_installed}
    assert installed_ids(logic) == defaults
    assert calls == [1], "refresh must notify the view exactly once"


# ----------------------------------------------------------------------
# Install / uninstall happy path
# ----------------------------------------------------------------------
def test_install_plugin_flags_it_and_reports_success() -> None:
    calls: List[int] = []
    logic = make_logic(refreshed=calls)

    logic.install_plugin("inventory")

    assert "inventory" in installed_ids(logic)
    assert logic.state.error_message == ""
    assert logic.state.success_message == (
        "Berhasil meng-install modul: Inventory Management"
    )
    assert logic.state.status_message == logic.state.success_message
    assert calls == [1], "the handler must refresh the view"


def test_uninstall_plugin_clears_the_flag_and_reports_success() -> None:
    calls: List[int] = []
    logic = make_logic(refreshed=calls)
    logic.install_plugin("inventory")
    calls.clear()

    logic.uninstall_plugin("inventory")

    assert "inventory" not in installed_ids(logic)
    assert logic.state.error_message == ""
    assert logic.state.success_message == (
        "Berhasil menghapus modul: Inventory Management"
    )
    assert calls == [1], "the handler must refresh the view"


def test_uninstall_can_drop_a_plugin_installed_by_default() -> None:
    logic = make_logic()
    assert "accounting" in installed_ids(logic)

    logic.uninstall_plugin("accounting")

    assert installed_ids(logic) == set()
    assert logic.state.error_message == ""


def test_install_is_idempotent() -> None:
    logic = make_logic()

    logic.install_plugin("pos")
    logic.install_plugin("pos")

    ids = [plugin.id for plugin in logic.state.plugins]
    assert ids.count("pos") == 1
    assert "pos" in installed_ids(logic)
    assert logic.state.error_message == ""


def test_plugin_id_is_trimmed_at_the_boundary() -> None:
    logic = make_logic()

    logic.install_plugin("  inventory  ")

    assert "inventory" in installed_ids(logic)
    assert logic.state.error_message == ""


# ----------------------------------------------------------------------
# Unknown / blank id
# ----------------------------------------------------------------------
@pytest.mark.parametrize("action", ["install_plugin", "uninstall_plugin"])
def test_unknown_plugin_id_is_reported_through_the_state(action: str) -> None:
    calls: List[int] = []
    logic = make_logic(refreshed=calls)
    before = installed_ids(logic)

    getattr(logic, action)("tidak-ada")

    assert logic.state.error_message == UNKNOWN_ID_MESSAGE
    assert logic.state.success_message == ""
    assert logic.state.status_message == UNKNOWN_ID_MESSAGE
    assert installed_ids(logic) == before, "a rejected request must not mutate"
    assert calls == [1], "refresh must still run so the view shows the error"


@pytest.mark.parametrize("plugin_id", ["", "   "])
def test_blank_plugin_id_is_rejected(plugin_id: str) -> None:
    logic = make_logic()

    logic.install_plugin(plugin_id)

    assert logic.state.error_message == UNKNOWN_ID_MESSAGE
    assert "inventory" not in installed_ids(logic)


# ----------------------------------------------------------------------
# Permissions
# ----------------------------------------------------------------------
def test_update_permission_is_required() -> None:
    calls: List[int] = []
    logic = make_logic(permissions=CAN_VIEW_ONLY, refreshed=calls)

    logic.install_plugin("inventory")

    assert logic.state.error_message == DENIED_MESSAGE
    assert logic.state.success_message == ""
    assert "inventory" not in installed_ids(logic)
    assert calls == [1]


def test_update_permission_allows_the_toggle() -> None:
    logic = make_logic(permissions=CAN_UPDATE)

    logic.uninstall_plugin("accounting")
    logic.install_plugin("pos")

    assert logic.state.error_message == ""
    assert installed_ids(logic) == {"pos"}


# ----------------------------------------------------------------------
# Volatility: in memory only, no table, no migration
# ----------------------------------------------------------------------
def test_install_status_is_not_shared_between_instances() -> None:
    first = make_logic()
    first.install_plugin("pos")

    second = make_logic()

    assert "pos" not in installed_ids(second), (
        "install status is volatile: a new instance falls back to the "
        "catalogue defaults"
    )
    assert installed_ids(second) == {"accounting"}


def test_toggling_never_mutates_the_catalogue() -> None:
    logic = make_logic()
    logic.uninstall_plugin("accounting")
    logic.install_plugin("pos")

    assert [plugin.id for plugin in PLUGIN_CATALOG if plugin.is_installed] == [
        "accounting"
    ]


def test_logic_never_reaches_the_database_layer() -> None:
    """Keep the status process-local: no session, no model, no migration."""
    source = LOGIC_PATH.read_text(encoding="utf-8")
    tree = ast.parse(source)
    imported = {
        node.module
        for node in ast.walk(tree)
        if isinstance(node, ast.ImportFrom) and node.module
    }
    assert not any(
        module.startswith(("model", "core.database", "alembic"))
        for module in imported
    ), f"plugin_manager_logic must stay in memory, found {sorted(imported)}"
    for forbidden in ("get_db_session", "session.add", "session.query"):
        assert forbidden not in source


def test_handlers_document_the_volatile_status() -> None:
    for handler in (PluginLogic.install_plugin, PluginLogic.uninstall_plugin):
        doc = (handler.__doc__ or "").lower()
        assert "volatile" in doc, f"{handler.__name__} must document volatility"
        assert "in-memory" in doc, f"{handler.__name__} must document in-memory"
    class_doc = (PluginLogic.__doc__ or "").lower()
    assert "volatile" in class_doc
    assert "migration" in class_doc
