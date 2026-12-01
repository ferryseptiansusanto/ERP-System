"""Group mode (consolidation) must be read-only for every operational module.

Two layers are verified here:

* :class:`core.base_logic.BaseLogic` refuses write actions in group mode, so the
  views disable add/edit/delete buttons, and
* the shared ``_mutate`` gateway of **every** writing logic rejects the write
  before a session is even opened (``BaseLogic.require_writable`` →
  ``AccessScope.require_writable``), including the modules that get their scope
  lazily from ``context_manager``.
"""

from __future__ import annotations

import ast
import importlib
import inspect
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import pytest

from core.access_scope import AccessScope
from core.context import AppContext, context_manager

PROJECT_ROOT = Path(__file__).resolve().parents[2]
MODULES_DIR = PROJECT_ROOT / "modules"

#: Constructor arguments for logics that need more than state/on_change/scope.
EXTRA_KWARGS = {
    "CompanyLogic": {"user_id": None, "is_global_admin": False},
}

#: ``_mutate`` gateways that must keep working in every context.
MUTATE_EXEMPT = {
    "login/login_logic.py": (
        "autentikasi/ganti password berjalan sebelum konteks ada dan tidak "
        "menulis data operasional"
    ),
}


def _attr_chain(node: ast.AST) -> list[str]:
    parts: list[str] = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    if isinstance(node, ast.Name):
        parts.append(node.id)
    return list(reversed(parts))


def _write_logic_classes() -> list[tuple[str, str]]:
    """Discover every ``BaseLogic`` subclass that owns a ``_mutate`` gateway."""
    found: list[tuple[str, str]] = []
    for path in sorted(MODULES_DIR.rglob("*_logic.py")):
        if "__pycache__" in path.parts:
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"))
        module_name = (
            path.relative_to(PROJECT_ROOT).with_suffix("").as_posix().replace("/", ".")
        )
        for node in tree.body:
            if not isinstance(node, ast.ClassDef):
                continue
            bases = {_attr_chain(base)[-1] for base in node.bases if _attr_chain(base)}
            if "BaseLogic" not in bases:
                continue
            has_mutate = any(
                isinstance(item, ast.FunctionDef) and item.name == "_mutate"
                for item in node.body
            )
            if has_mutate:
                found.append((module_name, node.name))
    return found


WRITE_CLASSES = _write_logic_classes()


def _build_logic(module_name: str, class_name: str, scope: AccessScope):
    module = importlib.import_module(module_name)
    state_module = importlib.import_module(module_name.replace("_logic", "_state"))
    logic_cls = getattr(module, class_name)
    state_cls = getattr(state_module, class_name.replace("Logic", "State"))
    kwargs = {"state": state_cls(), "on_change": lambda: None}
    if "scope" in inspect.signature(logic_cls.__init__).parameters:
        kwargs["scope"] = scope
    kwargs.update(EXTRA_KWARGS.get(class_name, {}))
    logic = logic_cls(**kwargs)
    # The write is rejected before the session opens; stub the reload so the
    # test never touches the database.
    logic.refresh = lambda: None
    return logic


def _group_scope() -> AccessScope:
    return AppContext(is_consolidated=True).to_scope()



def test_write_logic_classes_were_discovered() -> None:
    """Guard: the parametrised test below must not silently match nothing."""
    assert len(WRITE_CLASSES) >= 13


@pytest.mark.parametrize(
    ("module_name", "class_name"),
    WRITE_CLASSES,
    ids=[f"{module}.{name}" for module, name in WRITE_CLASSES],
)
def test_mutate_is_rejected_in_group_mode(module_name: str, class_name: str) -> None:
    context_manager.set(AppContext(is_consolidated=True))
    logic = _build_logic(module_name, class_name, _group_scope())
    executed: list[object] = []

    logic._mutate(lambda session: executed.append(session), "tidak boleh terjadi")

    assert executed == [], "operasi tulis tetap dijalankan pada mode grup"
    assert "Mode grup" in logic.state.error_message
    assert logic.state.success_message == ""


@pytest.mark.parametrize(
    ("module_name", "class_name"),
    WRITE_CLASSES,
    ids=[f"{module}.{name}" for module, name in WRITE_CLASSES],
)
def test_write_actions_are_disabled_in_group_mode(
    module_name: str, class_name: str
) -> None:
    context_manager.set(AppContext(is_consolidated=True))
    logic = _build_logic(module_name, class_name, _group_scope())

    assert logic.is_read_only() is True
    assert logic.can("create") is False
    assert logic.can("update") is False
    assert logic.can("delete") is False
    # Reading the consolidation reports stays allowed.
    assert logic.can("view") is True


def test_every_mutate_gateway_checks_the_read_only_mode() -> None:
    """Structural guarantee: no write path may bypass the group-mode gate."""
    offenders: list[str] = []
    for path in sorted(MODULES_DIR.rglob("*_logic.py")):
        if "__pycache__" in path.parts:
            continue
        relative = path.relative_to(MODULES_DIR).as_posix()
        if relative in MUTATE_EXEMPT:
            continue
        source = path.read_text(encoding="utf-8")
        tree = ast.parse(source)
        for node in ast.walk(tree):
            if not isinstance(node, ast.FunctionDef) or node.name != "_mutate":
                continue
            segment = ast.get_source_segment(source, node) or ""
            if "require_writable" not in segment:
                offenders.append(f"{relative}:{node.lineno}")
    assert offenders == [], (
        "_mutate tanpa require_writable(): " + ", ".join(offenders)
    )


def test_mutate_exemptions_are_still_valid() -> None:
    for name in MUTATE_EXEMPT:
        assert (MODULES_DIR / name).exists(), f"exemption stale: {name}"


def test_shell_shows_a_read_only_banner_in_group_mode() -> None:
    import flet as ft

    from modules.app_main.app_main_logic import AppMainLogic
    from modules.app_main.app_main_state import AppMainState
    from modules.app_main.app_main_view import AppMainView

    logic = AppMainLogic(state=AppMainState())
    view = AppMainView(
        page=SimpleNamespace(update=lambda: None, add=lambda *a, **k: None),
        logic=logic,
        view_provider=lambda spec: ft.Text("module"),
        categories=[],
        login_view=ft.Text("login"),
        dashboard_provider=lambda: ft.Text("dashboard"),
    )
    # Simulate an authenticated session so the shell body renders.
    logic.state.current_user = SimpleNamespace(id=uuid4())
    logic.state.ready = True

    context_manager.set(AppContext(is_consolidated=True))
    view.render()
    assert view.read_only_banner.visible is True

    context_manager.set(AppContext(branch_id=uuid4()))
    view.render()
    assert view.read_only_banner.visible is False


def test_branch_scope_keeps_write_actions_enabled() -> None:
    logic = _build_logic(
        "modules.sales.invoice.invoice_logic",
        "InvoiceLogic",
        AccessScope.for_branch(uuid4(), uuid4()),
    )

    assert logic.is_read_only() is False
    assert logic.can("create") is True
    assert logic.deny_reason("create").startswith("Anda tidak memiliki izin")


def test_company_consolidated_scope_keeps_write_actions_enabled() -> None:
    logic = _build_logic(
        "modules.master_data.warehouse.warehouse_logic",
        "WarehouseLogic",
        AccessScope.for_company(uuid4()),
    )

    assert logic.is_read_only() is False
    assert logic.can("create") is True


def test_read_only_is_derived_from_the_published_context() -> None:
    """Without an injected scope the group mode is still detected."""
    from modules.sales.invoice.invoice_logic import InvoiceLogic
    from modules.sales.invoice.invoice_state import InvoiceState

    context_manager.set(AppContext(is_consolidated=True))
    logic = InvoiceLogic(state=InvoiceState(), on_change=lambda: None)

    assert logic.has_scope() is False
    assert logic.is_read_only() is True
    assert logic.can("create") is False


def test_deny_reason_explains_group_mode() -> None:
    logic = _build_logic(
        "modules.sales.invoice.invoice_logic",
        "InvoiceLogic",
        _group_scope(),
    )
    assert "Mode grup" in logic.deny_reason("create")
    assert "izin" in logic.deny_reason("view")
