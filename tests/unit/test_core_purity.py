"""Contract test: ``core`` must not depend on ``model`` or ``modules``.

``10-architecture.md`` (Import direction) fixes the dependency arrow
``core <- model <- modules <- app_main <- main.py``: ``core`` is the bottom
layer and may only import itself. The refactor of T-A1/T-A2/T-A3 moved every
database-backed helper out of ``core`` into the identity domain
(``identity_service``, ``context_service``), so the layer can now be locked.

It parses the sources with :mod:`ast`, so a function-level (deferred) import is
caught too — that is exactly how ``core/context.py`` used to hide its
dependency on ``model``. Legitimate exceptions must be declared in
:data:`ALLOWED_DEPENDENCIES` with a reason; the list is currently empty and a
separate test fails when it is not, because a violation is fixed, not listed.

The runtime half is checked in a subprocess: importing ``core.permissions``,
``core.context``, or ``core.access_scope`` must not pull a single ``model.*``
module into ``sys.modules``.
"""

from __future__ import annotations

import ast
import subprocess
import sys
import textwrap
from pathlib import Path
from typing import Dict, Iterable, List

import pytest

from core import context as core_context
from core import permissions as core_permissions

PROJECT_ROOT = Path(__file__).resolve().parents[2]
CORE_DIR = PROJECT_ROOT / "core"

#: Packages the bottom layer may never import.
FORBIDDEN_PACKAGES = ("model", "modules")

#: Files exempted from the rule, with the reason. Must stay empty: the goal of
#: T-A1..T-A3 was exactly zero dependency from ``core`` on the layers above.
ALLOWED_DEPENDENCIES: Dict[str, str] = {}

#: Modules whose public surface must keep resolving after every refactor.
PUBLIC_SURFACES: Dict[str, object] = {
    "core/permissions.py": core_permissions,
    "core/context.py": core_context,
}

#: Names that were moved out of ``core``: they must not sneak back in.
MOVED_OUT_OF_CORE: Dict[str, tuple[str, ...]] = {
    "core/permissions.py": (
        "resolve_permissions",
        "user_can_access_branch",
        "user_can_access_company",
        "user_can_access_group",
    ),
    "core/context.py": (
        "CONTEXT_AUDIT_ACTION",
        "CONTEXT_AUDIT_TABLE",
        "activate_context",
        "load_saved_context",
        "record_context_switch",
        "resolve_context",
        "save_context_preference",
        "switch_context",
        "switch_to_branch",
        "switch_to_entity",
        "switch_to_group",
    ),
}

#: ``core`` modules whose import must stay free of ``model``.
IMPORT_PURITY = ("core.permissions", "core.context", "core.access_scope")


# ----------------------------------------------------------------------
# AST helpers
# ----------------------------------------------------------------------
def _module_root(module: str | None) -> str:
    """Return the top-level package of a dotted module path."""
    return (module or "").split(".")[0]


def _core_files() -> List[Path]:
    return sorted(
        path
        for path in CORE_DIR.glob("*.py")
        if path.name != "__init__.py" and "__pycache__" not in path.parts
    )


def _relative(path: Path) -> str:
    return path.relative_to(PROJECT_ROOT).as_posix()


def _checked_files() -> List[Path]:
    return [
        path for path in _core_files() if path.name not in ALLOWED_DEPENDENCIES
    ]


def audit_source(
    name: str, source: str, forbidden: Iterable[str] = FORBIDDEN_PACKAGES
) -> List[str]:
    """Return every forbidden import found in one ``core`` module source."""
    banned = set(forbidden)
    problems: List[str] = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if _module_root(alias.name) in banned:
                    problems.append(
                        f"{name}:{node.lineno} mengimpor '{alias.name}'"
                    )
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                # A relative import stays inside ``core`` by construction.
                continue
            if _module_root(node.module) in banned:
                problems.append(
                    f"{name}:{node.lineno} mengimpor '{node.module}'"
                )
    return problems


def _run_isolated(source: str) -> str:
    """Run ``source`` in a fresh interpreter rooted at the project."""
    completed = subprocess.run(
        [sys.executable, "-c", source],
        cwd=str(PROJECT_ROOT),
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert completed.returncode == 0, completed.stderr
    return completed.stdout.strip()


# ----------------------------------------------------------------------
# (a) and (b): no file in core/ may import model or modules
# ----------------------------------------------------------------------
FILES = _core_files()


def test_core_files_were_discovered() -> None:
    """Guard: the parametrised tests below must not silently match nothing."""
    assert len(FILES) >= 10, f"hanya {len(FILES)} modul core terdeteksi"


@pytest.mark.parametrize("path", _checked_files(), ids=_relative)
def test_core_never_imports_model(path: Path) -> None:
    """``core`` is the bottom layer: it cannot know the ORM models."""
    problems = audit_source(
        _relative(path), path.read_text(encoding="utf-8"), ("model",)
    )
    assert problems == [], "\n".join(problems)


@pytest.mark.parametrize("path", _checked_files(), ids=_relative)
def test_core_never_imports_modules(path: Path) -> None:
    """``core`` cannot import the layer above it (no service, no module)."""
    problems = audit_source(
        _relative(path), path.read_text(encoding="utf-8"), ("modules",)
    )
    assert problems == [], "\n".join(problems)


def test_dependency_allow_list_is_empty() -> None:
    """A violation is fixed, never whitelisted (T-A1..T-A3 removed them all)."""
    assert ALLOWED_DEPENDENCIES == {}, (
        "whitelist dependensi core harus kosong; perbaiki impornya, "
        f"jangan didaftarkan: {sorted(ALLOWED_DEPENDENCIES)}"
    )


def test_dependency_allow_list_entries_exist() -> None:
    """A stale exemption would silently hide the wrong file."""
    missing = [name for name in ALLOWED_DEPENDENCIES if not (CORE_DIR / name).exists()]
    assert missing == [], f"entri whitelist tidak ditemukan: {missing}"


# ----------------------------------------------------------------------
# The checker itself must catch what it claims to catch
# ----------------------------------------------------------------------
def test_checker_detects_top_level_and_deferred_imports() -> None:
    """A function-level import is a dependency too, so it must be reported."""
    sample = textwrap.dedent(
        """
        from model.auth import User
        import model.models

        def resolve(session):
            from modules.identity.identity_service import resolve_permissions
            return resolve_permissions(session, None)
        """
    )
    problems = audit_source("demo.py", sample)
    assert len(problems) == 3, problems
    assert any("model.auth" in problem for problem in problems)
    assert any("model.models" in problem for problem in problems)
    assert any("modules.identity" in problem for problem in problems)


def test_checker_accepts_a_pure_core_module() -> None:
    """Third-party and ``core`` imports are not the checker's business."""
    sample = textwrap.dedent(
        """
        from __future__ import annotations

        import json
        from typing import Optional

        from core.access_scope import AccessScope

        def dump(value: Optional[str]) -> str:
            return json.dumps(value)
        """
    )
    assert audit_source("demo.py", sample) == []


# ----------------------------------------------------------------------
# (c) importing a core module must not pull model/modules into sys.modules
# ----------------------------------------------------------------------
@pytest.mark.parametrize("module_name", IMPORT_PURITY)
def test_importing_a_core_module_does_not_pull_model(module_name: str) -> None:
    """A deferred import must not hide the ORM dependency at runtime either."""
    loaded = _run_isolated(
        "import sys\n"
        f"import {module_name}\n"
        "names = [m for m in sys.modules if m == 'model' or m.startswith('model.')]\n"
        "print(','.join(sorted(names)))\n"
    )
    assert loaded == "", f"{module_name} menyeret modul model: {loaded}"


@pytest.mark.parametrize("module_name", IMPORT_PURITY)
def test_importing_a_core_module_does_not_pull_modules(module_name: str) -> None:
    """The reverse arrow is forbidden as well: ``core`` never loads ``modules``."""
    loaded = _run_isolated(
        "import sys\n"
        f"import {module_name}\n"
        "names = [m for m in sys.modules "
        "if m == 'modules' or m.startswith('modules.')]\n"
        "print(','.join(sorted(names)))\n"
    )
    assert loaded == "", f"{module_name} menyeret modul aplikasi: {loaded}"


# ----------------------------------------------------------------------
# (d) the public surface must keep resolving after every refactor
# ----------------------------------------------------------------------
@pytest.mark.parametrize("name", sorted(PUBLIC_SURFACES))
def test_public_exports_resolve(name: str) -> None:
    """Every ``__all__`` entry has to be a real attribute of the module."""
    module = PUBLIC_SURFACES[name]
    exported = getattr(module, "__all__", None)
    assert isinstance(exported, (list, tuple)), (
        f"{name} tidak mendefinisikan __all__ (export menggantung tidak terdeteksi)"
    )
    assert exported, f"__all__ {name} kosong"
    missing = [item for item in exported if not hasattr(module, item)]
    assert missing == [], f"{name} mengekspor nama yang tidak ada: {missing}"


@pytest.mark.parametrize("name", sorted(PUBLIC_SURFACES))
def test_public_exports_are_unique(name: str) -> None:
    """A duplicated name in ``__all__`` hides a real export."""
    exported = list(PUBLIC_SURFACES[name].__all__)
    duplicates = sorted({item for item in exported if exported.count(item) > 1})
    assert duplicates == [], f"{name} punya duplikat di __all__: {duplicates}"


@pytest.mark.parametrize("name", sorted(MOVED_OUT_OF_CORE))
def test_moved_helpers_are_not_re_exported(name: str) -> None:
    """A compatibility re-export would recreate the forbidden dependency."""
    module = PUBLIC_SURFACES[name]
    leftovers = [item for item in MOVED_OUT_OF_CORE[name] if hasattr(module, item)]
    assert leftovers == [], (
        f"{name} masih menyediakan {leftovers}; arahkan pemanggil ke "
        "modules.identity.*_service"
    )
