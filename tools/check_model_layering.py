"""Static guard for the model package layering rules.

Checks every ``model/<domain>.py`` (the barrel and the compatibility façade are
excluded) against ``.cline/rules/15-model-layout.md``:

1. ``from __future__ import annotations`` is present.
2. A domain module imports nothing from ``model.*`` except ``model.base``.
   Domain files therefore never import each other, which is what removes
   circular imports.
3. Class annotations never reference another mapped class as a bare name; the
   forward reference must be a string (``Mapped["Company"]``).
4. ``relationship()`` never receives a class object; targets stay string based
   (``relationship("Line", ...)``, ``remote_side="Model.id"``, ...).

Usage:

    uv run python tools/check_model_layering.py
"""

from __future__ import annotations

import ast
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MODEL_DIR = ROOT / "model"
SKIP = {"__init__.py", "models.py"}
FUTURE_IMPORT = "from __future__ import annotations"
SHARED_MODULE = "model.base"
STRING_ONLY_KEYWORDS = {"secondary", "remote_side", "primaryjoin", "secondaryjoin"}


def _annotation_bare_classes(node: ast.AST, class_names: set[str]) -> list[str]:
    return [
        sub.id
        for sub in ast.walk(node)
        if isinstance(sub, ast.Name) and sub.id in class_names
    ]


def _mapped_class_names(trees: dict[Path, ast.Module]) -> set[str]:
    """Only classes that map a table need string forward references.

    Enums, ``Base``, and the mixins live in ``model.base`` and are imported
    explicitly, so a bare ``Mapped[DocumentStatus]`` is correct there.
    """
    names: set[str] = set()
    for tree in trees.values():
        for node in ast.walk(tree):
            if not isinstance(node, ast.ClassDef):
                continue
            for stmt in node.body:
                if not isinstance(stmt, ast.Assign):
                    continue
                targets = {t.id for t in stmt.targets if isinstance(t, ast.Name)}
                if "__tablename__" in targets and isinstance(stmt.value, ast.Constant):
                    names.add(node.name)
    return names


def check_file(path: Path, mapped_names: set[str]) -> list[str]:
    source = path.read_text(encoding="utf-8")
    tree = ast.parse(source)
    problems: list[str] = []

    if FUTURE_IMPORT not in source:
        problems.append(f"{path.name}: missing '{FUTURE_IMPORT}'")

    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module:
            if node.module.startswith("model") and node.module != SHARED_MODULE:
                problems.append(
                    f"{path.name}:{node.lineno}: imports '{node.module}' - a domain "
                    f"module may only import '{SHARED_MODULE}'"
                )
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name == "model" or alias.name.startswith("model."):
                    if alias.name == SHARED_MODULE:
                        continue
                    problems.append(
                        f"{path.name}:{node.lineno}: imports '{alias.name}' - a "
                        f"domain module may only import '{SHARED_MODULE}'"
                    )

    for cls in [n for n in tree.body if isinstance(n, ast.ClassDef)]:
        for stmt in cls.body:
            if isinstance(stmt, ast.AnnAssign):
                for bare in _annotation_bare_classes(stmt.annotation, mapped_names):
                    target = getattr(stmt.target, "id", "<attr>")
                    problems.append(
                        f"{path.name}:{stmt.lineno}: {cls.name}.{target} annotates "
                        f"'{bare}' as a bare class - use the string form "
                        f'Mapped["{bare}"]'
                    )
                value = stmt.value
            elif isinstance(stmt, ast.Assign):
                value = stmt.value
            else:
                continue
            if not (isinstance(value, ast.Call) and isinstance(value.func, ast.Name)):
                continue
            if value.func.id != "relationship":
                continue
            line = stmt.lineno
            if value.args and not isinstance(value.args[0], ast.Constant):
                problems.append(
                    f"{path.name}:{line}: relationship() target is not a string - "
                    f'pass relationship("Other") instead of the class object'
                )
            for keyword in value.keywords:
                if keyword.arg in STRING_ONLY_KEYWORDS and not isinstance(
                    keyword.value, ast.Constant
                ):
                    problems.append(
                        f"{path.name}:{line}: relationship({keyword.arg}=...) must "
                        f"be the string form"
                    )
    return problems


def main() -> int:
    paths = sorted(p for p in MODEL_DIR.glob("*.py") if p.name not in SKIP)
    trees = {path: ast.parse(path.read_text(encoding="utf-8")) for path in paths}
    mapped_names = _mapped_class_names(trees)

    problems = [issue for path in paths for issue in check_file(path, mapped_names)]
    if problems:
        print("model layering problems found:")
        for problem in problems:
            print(f"  - {problem}")
        return 1

    print(
        f"model layering OK: {len(paths)} domain modules, "
        f"{len(mapped_names)} mapped classes, no cross-domain imports"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
