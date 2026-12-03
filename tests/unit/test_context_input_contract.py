"""Contract test: ``company_id`` / ``entity_id`` never come from user input.

Per ``11-context-switching.md`` the active company/branch is resolved from
:data:`core.context.context_manager`; a form must never be able to choose the
scope of an operational query or a new document.

Two kinds of modules may still mention a company id:

* the modules that *administer* those registers (perusahaan, penugasan user) —
  there the id identifies the record being edited and is re-validated, and
* the application shell, which turns a location selection into the published
  context.

Everything else is checked by this test: no ``company_id``/``entity_id``
parameter and no ``company_id=`` keyword passed to a function.
"""

from __future__ import annotations

import ast
import textwrap
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[2]
MODULES_DIR = PROJECT_ROOT / "modules"

CONTEXT_PARAMS = frozenset({"company_id", "entity_id"})

#: Modules allowed to mention a company/entity id, with the reason.
ALLOWED_CONTEXT_PARAMS = {
    "master_data/company/company_logic.py": (
        "register perusahaan: id adalah record yang dikelola, divalidasi "
        "_get_accessible_company / _require_company_management"
    ),
    "master_data/company/company_view.py": (
        "form register perusahaan/cabang (id divalidasi oleh logic)"
    ),
    "user_manager/user_manager_logic.py": (
        "penugasan akses user: id dibatasi _scoped_company_ids / "
        "_visible_branch_ids"
    ),
    "user_manager/user_manager_view.py": "form penugasan akses user",
    "app_main/app_main_coordinator.py": (
        "shell aplikasi: mengubah pilihan lokasi menjadi context yang "
        "dipublikasikan ke context_manager"
    ),
    "identity/identity_service.py": (
        "resolusi izin: company_id adalah konteks yang DIVALIDASI "
        "(_is_company_member mewajibkan membership, holding admin dikecualikan), "
        "bukan scope yang diterima dari form"
    ),
    "identity/context_service.py": (
        "resolver konteks: entity_id/branch_id/group_id adalah target yang "
        "DIVALIDASI terhadap baris akses user sebelum dipublikasikan "
        "(user_can_access_*), bukan scope yang diterima dari form"
    ),
}


def _attr_chain(node: ast.AST) -> list[str]:
    """Return the dotted parts of an expression (``self.logic.save``)."""
    parts: list[str] = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    if isinstance(node, ast.Name):
        parts.append(node.id)
    return list(reversed(parts))


def _param_names(function: ast.AST) -> set[str]:
    args = function.args
    return {
        param.arg
        for param in list(args.posonlyargs) + list(args.args) + list(args.kwonlyargs)
    }


def audit_source(name: str, source: str) -> list[str]:
    """Return every context-id leak found in one module source."""
    tree = ast.parse(source)
    problems: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            leaked = _param_names(node) & CONTEXT_PARAMS
            if leaked:
                problems.append(
                    f"{name}:{node.lineno} {node.name}() menerima parameter "
                    f"{sorted(leaked)}"
                )
        elif isinstance(node, ast.Call):
            chain = _attr_chain(node.func)
            callee = chain[-1] if chain else ""
            # Model/snapshot constructors (``Warehouse(...)``) are allowed: they
            # are how the active scope gets stamped onto a new row.
            if not callee or callee[:1].isupper():
                continue
            leaked = {
                keyword.arg
                for keyword in node.keywords
                if keyword.arg in CONTEXT_PARAMS
            }
            if leaked:
                problems.append(
                    f"{name}:{node.lineno} {callee}(...) dipanggil dengan "
                    f"{sorted(leaked)}"
                )
    return problems


def _module_files() -> list[Path]:
    return sorted(
        path
        for path in MODULES_DIR.rglob("*.py")
        if "__pycache__" not in path.parts
    )


def _relative(path: Path) -> str:
    return path.relative_to(MODULES_DIR).as_posix()


def _checked_files() -> list[Path]:
    return [
        path
        for path in _module_files()
        if _relative(path) not in ALLOWED_CONTEXT_PARAMS
    ]


# ----------------------------------------------------------------------
# Contract tests
# ----------------------------------------------------------------------
@pytest.mark.parametrize(
    "path", _checked_files(), ids=lambda path: _relative(path)
)
def test_module_never_takes_the_company_from_the_form(path: Path) -> None:
    """No operational module may receive or forward a company/entity id."""
    problems = audit_source(_relative(path), path.read_text(encoding="utf-8"))
    assert problems == [], "\n".join(problems)


def test_allow_list_has_no_stale_entries() -> None:
    missing = [
        name for name in ALLOWED_CONTEXT_PARAMS if not (MODULES_DIR / name).exists()
    ]
    assert missing == [], f"entri ALLOWED_CONTEXT_PARAMS tidak ditemukan: {missing}"


def test_shell_publishes_and_reads_the_scope_from_the_context() -> None:
    """The shell is the only mapping from a location pick to a scope."""
    source = (MODULES_DIR / "app_main/app_main_coordinator.py").read_text(
        encoding="utf-8"
    )
    assert "activate_context(context" in source
    assert "context_manager.get().to_scope()" in source


def test_warehouse_module_stamps_the_company_from_the_scope() -> None:
    """Company-level master data must derive the company from the context."""
    source = (MODULES_DIR / "master_data/warehouse/warehouse_logic.py").read_text(
        encoding="utf-8"
    )
    assert "scope.stamp_company()" in source
    assert "company_id: Optional[UUID] = None" not in source


def test_checker_detects_a_context_id_leak() -> None:
    sample = textwrap.dedent(
        """
        class DemoLogic:
            def create_row(self, company_id=None):
                self.logic.save(company_id=company_id)
                session.add(Row(company_id=company_id))
        """
    )
    problems = audit_source("demo_logic.py", sample)
    assert len(problems) == 2
    assert any("create_row()" in problem for problem in problems)
    assert any("save(...)" in problem for problem in problems)
