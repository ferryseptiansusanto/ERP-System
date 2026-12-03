"""Contract test: operational modules must use ``AccessScope``.

This test is the executable version of the Tahap 3 rule:

* reads go through ``scope.apply(query, Model)`` /
  ``apply_company`` / ``apply_with_shared``,
* writes stamp new rows with ``scope.stamp()`` / ``scope.stamp_company()``,
* every operational module accepts a ``scope`` to inject.

It parses the source with :mod:`ast`, so a module that forgets the scope fails
here instead of silently leaking another company's data at runtime. Legitimate
exceptions must be declared in code with a ``# scope-exempt: <reason>`` comment
or, for whole modules, in :data:`UNSCOPED_LOGIC` with a reason.
"""

from __future__ import annotations

import ast
import textwrap
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[2]
MODULES_DIR = PROJECT_ROOT / "modules"

#: Logic modules without a company/branch dimension. Their tables are global
#: (or they *are* the company register), so ``AccessScope`` does not apply.
UNSCOPED_LOGIC = {
    "master_data/company/company_logic.py": (
        "register perusahaan/cabang: akses difilter lewat assignment pengguna"
    ),
    "master_data/contact/contact_logic.py": (
        "master data global (tabel partners tanpa company_id)"
    ),
    "master_data/product/product_logic.py": (
        "master data global (tabel products tanpa company_id)"
    ),
    "master_data/uom/uom_logic.py": (
        "master data global (tabel unit_of_measures tanpa company_id)"
    ),
    "role_manager/role_manager_logic.py": "tabel auth global (roles/permissions)",
    "user_manager/user_manager_logic.py": "tabel auth global + assignment akses",
    "login/login_logic.py": "autentikasi berjalan sebelum konteks aktif",
    "plugin_manager/plugin_manager_logic.py": (
        "katalog plugin disimpan di memori"
    ),
    "group/group_logic.py": (
        "tabel grup bersifat global (tanpa company_id/branch_id); akses "
        "dikontrol katalog permission group_ownership"
    ),
    "intercompany/intercompany_logic.py": (
        "tabel intercompany bersifat global (tanpa company_id/branch_id); "
        "akses dikontrol katalog permission group_intercompany dan keanggotaan grup"
    ),
    "app_main/app_main_logic.py": (
        "shell aplikasi: hanya mengelola state UI dan mempublikasikan konteks"
    ),
}

#: Models that carry ``company_id``/``branch_id`` (BranchScopedMixin).
BRANCH_SCOPED_MODELS = frozenset(
    {
        "CustomerInvoice",
        "DeliveryOrder",
        "GoodsReceipt",
        "JournalEntry",
        "PurchaseOrder",
        "PurchaseRequest",
        "Quotation",
        "SalesOrder",
        "StockMove",
        "StockOpname",
        "VendorBill",
    }
)

#: ``scope.<name>()`` calls that make a read scoped.
SCOPE_READ_CALLS = frozenset(
    {
        "apply",
        "apply_company",
        "apply_with_shared",
        "matches",
        "matches_company",
        "matches_company_or_shared",
    }
)

#: ``scope.<name>()`` calls that stamp a new row.
SCOPE_WRITE_CALLS = frozenset({"stamp", "stamp_company"})

EXEMPT_MARKER = "# scope-exempt:"


# ----------------------------------------------------------------------
# AST helpers
# ----------------------------------------------------------------------
def _attr_chain(node: ast.AST) -> list[str]:
    """Return the dotted parts of an expression (``self.scope.stamp``)."""
    parts: list[str] = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    if isinstance(node, ast.Name):
        parts.append(node.id)
    return list(reversed(parts))


def _functions(tree: ast.AST) -> list[ast.AST]:
    """Every function/method definition in the module."""
    return [
        node
        for node in ast.walk(tree)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
    ]


def _calls_method(node: ast.AST, target: str, method: str) -> bool:
    """True when ``node`` contains ``<target>.<method>(``."""
    for child in ast.walk(node):
        if not isinstance(child, ast.Call):
            continue
        chain = _attr_chain(child.func)
        if len(chain) >= 2 and chain[-2] == target and chain[-1] == method:
            return True
    return False


def _scope_calls(node: ast.AST) -> set[str]:
    """Names of the ``scope.<name>()`` calls used inside ``node``."""
    names: set[str] = set()
    for child in ast.walk(node):
        if not isinstance(child, ast.Call):
            continue
        chain = _attr_chain(child.func)
        if len(chain) >= 2 and chain[-2] == "scope":
            names.add(chain[-1])
    return names


def _declares_scope(function: ast.AST) -> bool:
    """True when the function signature declares a ``scope`` parameter."""
    args = function.args
    params = list(args.posonlyargs) + list(args.args) + list(args.kwonlyargs)
    return any(param.arg == "scope" for param in params)


def _is_exempt(function: ast.AST, source: str) -> bool:
    """True when the function is annotated ``# scope-exempt: <reason>``."""
    return EXEMPT_MARKER in (ast.get_source_segment(source, function) or "")


def audit_source(name: str, source: str) -> list[str]:
    """Return the scope-contract violations found in one source file."""
    tree = ast.parse(source)
    problems: list[str] = []
    for function in _functions(tree):
        if _is_exempt(function, source):
            continue
        reads = _calls_method(function, "session", "query") or _calls_method(
            function, "session", "get"
        )
        writes = _calls_method(function, "session", "add")
        used = _scope_calls(function)
        is_helper = function.name.startswith(("_load", "_get"))
        if writes and not (used & SCOPE_WRITE_CALLS):
            problems.append(
                f"{name}:{function.lineno} {function.name}() menambah data tanpa "
                "scope.stamp()/stamp_company()"
            )
        if reads and is_helper and not (used & SCOPE_READ_CALLS):
            problems.append(
                f"{name}:{function.lineno} {function.name}() membaca data tanpa "
                "scope.apply*()/matches*()"
            )
    return problems


def _logic_files() -> list[Path]:
    return sorted(
        path
        for path in MODULES_DIR.rglob("*_logic.py")
        if "__pycache__" not in path.parts
    )


def _service_files() -> list[Path]:
    return sorted(
        path
        for path in MODULES_DIR.rglob("*_service.py")
        if "__pycache__" not in path.parts
    )


def _relative(path: Path) -> str:
    return path.relative_to(MODULES_DIR).as_posix()


def _scoped_logic_files() -> list[Path]:
    return [path for path in _logic_files() if _relative(path) not in UNSCOPED_LOGIC]


# ----------------------------------------------------------------------
# Contract tests
# ----------------------------------------------------------------------
@pytest.mark.parametrize(
    "path", _scoped_logic_files(), ids=lambda path: _relative(path)
)
def test_scoped_logic_module_uses_the_scope(path: Path) -> None:
    """Reads apply the scope, writes stamp it (no silent exception)."""
    problems = audit_source(_relative(path), path.read_text(encoding="utf-8"))
    assert problems == [], "\n".join(problems)


@pytest.mark.parametrize(
    "path", _scoped_logic_files(), ids=lambda path: _relative(path)
)
def test_operational_logic_module_accepts_a_scope(path: Path) -> None:
    """Every operational module has an injection point for the scope."""
    source = path.read_text(encoding="utf-8")
    tree = ast.parse(source)
    assert any(
        _declares_scope(function) for function in _functions(tree)
    ), f"{_relative(path)} tidak menerima parameter scope"

    for node in tree.body:
        if not isinstance(node, ast.ClassDef):
            continue
        bases = {_attr_chain(base)[-1] for base in node.bases if _attr_chain(base)}
        if "BaseLogic" not in bases:
            continue
        init = next(
            (
                item
                for item in node.body
                if isinstance(item, ast.FunctionDef) and item.name == "__init__"
            ),
            None,
        )
        assert init is not None, f"{node.name} tidak punya __init__"
        passes_scope = any(
            keyword.arg == "scope"
            for call in ast.walk(init)
            if isinstance(call, ast.Call)
            for keyword in call.keywords
        )
        assert passes_scope, (
            f"{node.name} tidak meneruskan scope ke super().__init__()"
        )


@pytest.mark.parametrize(
    "path", _service_files(), ids=lambda path: _relative(path)
)
def test_service_helpers_require_a_scope(path: Path) -> None:
    """Query helpers that touch the database must demand a scope."""
    source = path.read_text(encoding="utf-8")
    tree = ast.parse(source)
    for function in _functions(tree):
        if _is_exempt(function, source):
            continue
        queries = _calls_method(function, "session", "query") or _calls_method(
            function, "session", "get"
        )
        if not queries:
            continue
        assert _declares_scope(function), (
            f"{_relative(path)}:{function.lineno} {function.name}() harus "
            "menerima parameter scope"
        )


def test_unscoped_allow_list_has_no_stale_entries() -> None:
    missing = [name for name in UNSCOPED_LOGIC if not (MODULES_DIR / name).exists()]
    assert missing == [], f"entri UNSCOPED_LOGIC tidak ditemukan: {missing}"


def test_unscoped_modules_never_touch_branch_scoped_models() -> None:
    """An exemption is only valid for tables without company/branch columns."""
    for name in UNSCOPED_LOGIC:
        source = (MODULES_DIR / name).read_text(encoding="utf-8")
        tree = ast.parse(source)
        imported = {
            alias.name
            for node in ast.walk(tree)
            if isinstance(node, ast.ImportFrom)
            for alias in node.names
        }
        overlap = imported & BRANCH_SCOPED_MODELS
        assert not overlap, (
            f"{name} masuk allow-list tetapi memakai model {sorted(overlap)} "
            "yang wajib di-scope"
        )


def test_checker_detects_missing_scope() -> None:
    """The checker itself must catch both kinds of violation."""
    sample = textwrap.dedent(
        """
        class DemoLogic:
            def _load_rows(self, session):
                return session.query(Product).all()

            def create_row(self, session):
                session.add(Product(sku="X"))

            def _load_scoped(self, session):
                return self.scope.apply(session.query(Product), Product)

            def create_scoped(self, session):
                session.add(Product(**self.scope.stamp_company(), sku="Y"))
        """
    )
    problems = audit_source("demo_logic.py", sample)
    assert len(problems) == 2
    assert any("_load_rows" in problem for problem in problems)
    assert any("create_row" in problem for problem in problems)


def test_exempt_marker_skips_a_declared_exception() -> None:
    sample = textwrap.dedent(
        """
        class DemoLogic:
            def _load_global(self, session):
                # scope-exempt: master data global tanpa company_id
                return session.query(Product).all()
        """
    )
    assert audit_source("demo_logic.py", sample) == []
