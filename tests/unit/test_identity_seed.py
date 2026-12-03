"""Bootstrap contract tests: default roles, catalog permissions, default grants.

Pure unit tests — no database connection. ``identity_service`` owns the seeding
that used to live in ``core/seed.py``, so the rules asserted here are:

* ``_granted_codes`` turns a ``module -> actions`` map into real permission
  codes and drops anything the catalog does not define,
* ``DEFAULT_ROLE_GRANTS`` only references modules/actions that exist in
  ``core.module_catalog.MODULES`` (a stale entry would silently grant nothing),
* the seed functions are idempotent: roles are only created for an empty table,
  permissions only ever get added, and default grants only run once,
* the seeding is never wrapped in ``_mutate()`` — that wrapper opens its own
  session and calls ``refresh()``, which would recurse.

The seed functions are exercised with a tiny fake session, so the guards are
proven without PostgreSQL.
"""

from __future__ import annotations

import ast
import importlib.util
import inspect
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Dict, List, Sequence
from uuid import uuid4

from core.module_catalog import (
    CATALOG_CODES,
    MODULE_BY_ID,
    build_code,
    permission_definitions,
)
from model.auth import Permission, Role, RolePermission
from modules.identity.identity_service import (
    DEFAULT_ROLES,
    DEFAULT_ROLE_GRANTS,
    _granted_codes,
    seed_default_role_permissions,
    seed_default_roles,
    seed_permissions,
)

ROOT = Path(__file__).resolve().parents[2]


# ----------------------------------------------------------------------
# Fake session: just enough of the query API for the seed guards
# ----------------------------------------------------------------------
class _FakeQuery:
    """Stand-in for ``session.query(...)`` with the two shapes seeding uses."""

    def __init__(self, rows: Sequence[Any]) -> None:
        self._rows = list(rows)

    def count(self) -> int:
        return len(self._rows)

    def all(self) -> List[Any]:
        return self._rows


class _FakeSession:
    """Rows are keyed by the queried model/column; nothing is persisted."""

    def __init__(self, rows: Dict[Any, Sequence[Any]] | None = None) -> None:
        self.rows: Dict[Any, Sequence[Any]] = dict(rows or {})
        self.added: List[Any] = []
        self.flush_count = 0

    def query(self, *columns: Any) -> _FakeQuery:
        return _FakeQuery(self.rows.get(columns[0], []))

    def add(self, row: Any) -> None:
        self.added.append(row)

    def flush(self) -> None:
        self.flush_count += 1


def _permission_rows(*codes: str) -> Dict[str, Any]:
    """Stand-in for the ``permissions`` table rows keyed by code."""
    return {code: SimpleNamespace(code=code, id=uuid4()) for code in codes}


def _source(relative: str) -> str:
    return (ROOT / relative).read_text(encoding="utf-8")


def _call_names(function: ast.AST) -> set[str]:
    """Names of every function/method called inside ``function``."""
    names: set[str] = set()
    for node in ast.walk(function):
        if not isinstance(node, ast.Call):
            continue
        target = node.func
        if isinstance(target, ast.Name):
            names.add(target.id)
        elif isinstance(target, ast.Attribute):
            names.add(target.attr)
    return names


def _method(relative: str, class_name: str, method_name: str) -> ast.AST:
    """Return the ``class_name.method_name`` definition of one source file."""
    tree = ast.parse(_source(relative))
    for node in ast.walk(tree):
        if not isinstance(node, ast.ClassDef) or node.name != class_name:
            continue
        for item in node.body:
            if isinstance(item, ast.FunctionDef) and item.name == method_name:
                return item
    raise AssertionError(f"{class_name}.{method_name} tidak ditemukan di {relative}")


# ----------------------------------------------------------------------
# _granted_codes
# ----------------------------------------------------------------------
def test_granted_codes_resolves_module_actions_into_codes() -> None:
    """``module -> actions`` becomes the canonical ``module.action`` codes."""
    permissions = _permission_rows(
        "sales_invoice.view", "sales_invoice.create", "master_data_contact.view"
    )
    codes = _granted_codes({"sales_invoice": ("view", "create")}, permissions)
    assert list(codes) == ["sales_invoice.create", "sales_invoice.view"]


def test_granted_codes_drops_codes_missing_from_the_table() -> None:
    """A grant whose permission row does not exist is skipped, not invented."""
    permissions = _permission_rows("sales_invoice.view")
    codes = _granted_codes({"sales_invoice": ("view", "delete")}, permissions)
    assert list(codes) == ["sales_invoice.view"]


def test_granted_codes_deduplicates_repeated_actions() -> None:
    permissions = _permission_rows("sales_invoice.view")
    codes = _granted_codes({"sales_invoice": ("view", "view")}, permissions)
    assert list(codes) == ["sales_invoice.view"]


def test_granted_codes_sorts_the_result() -> None:
    permissions = _permission_rows("sales_invoice.view", "accounting_coa.view")
    codes = _granted_codes(
        {"sales_invoice": ("view",), "accounting_coa": ("view",)}, permissions
    )
    assert list(codes) == ["accounting_coa.view", "sales_invoice.view"]


def test_empty_grant_map_means_every_permission() -> None:
    """The ``admin`` role carries an empty map: every catalog permission."""
    permissions = _permission_rows("catalog_a.view", "catalog_b.view")
    codes = _granted_codes({}, permissions)
    assert list(codes) == ["catalog_a.view", "catalog_b.view"]


def test_granted_codes_without_rows_is_empty() -> None:
    assert list(_granted_codes({"sales_invoice": ("view",)}, {})) == []
    assert list(_granted_codes({}, {})) == []


# ----------------------------------------------------------------------
# DEFAULT_ROLES / DEFAULT_ROLE_GRANTS vs the module catalog
# ----------------------------------------------------------------------
def test_default_roles_are_unique_and_scoped() -> None:
    codes = [code for code, _, _, _ in DEFAULT_ROLES]
    assert len(codes) == len(set(codes))
    assert set(codes) == {"admin", "kasir", "manager"}
    for _, name, level, scope in DEFAULT_ROLES:
        assert name.strip()
        assert isinstance(level, int)
        assert level >= 1
        assert scope in {"GLOBAL", "BRANCH"}


def test_admin_is_the_level_one_global_role() -> None:
    """``_is_holding_admin`` only recognises level 1 with a GLOBAL scope."""
    admins = [entry for entry in DEFAULT_ROLES if entry[0] == "admin"]
    assert len(admins) == 1
    _, _, level, scope = admins[0]
    assert level == 1
    assert scope == "GLOBAL"


def test_every_granted_role_is_created_by_the_seeder() -> None:
    """A grant for a role the seeder never creates would be dead config."""
    seeded = {code for code, _, _, _ in DEFAULT_ROLES}
    assert set(DEFAULT_ROLE_GRANTS) <= seeded


def test_admin_grant_map_is_empty_meaning_all_permissions() -> None:
    assert DEFAULT_ROLE_GRANTS["admin"] == {}


def test_every_grant_module_exists_in_the_catalog() -> None:
    known = set(MODULE_BY_ID)
    for role_code, module_grants in DEFAULT_ROLE_GRANTS.items():
        unknown = sorted(set(module_grants) - known)
        assert unknown == [], f"{role_code} memakai modul tak dikenal: {unknown}"


def test_every_granted_action_is_exposed_by_its_module() -> None:
    """A read-only module may only be granted ``view``."""
    for role_code, module_grants in DEFAULT_ROLE_GRANTS.items():
        for module_id, actions in module_grants.items():
            allowed = set(MODULE_BY_ID[module_id].actions)
            unknown = sorted(set(actions) - allowed)
            assert unknown == [], (
                f"{role_code}:{module_id} memakai aksi di luar katalog: {unknown}"
            )


def test_every_grant_code_exists_in_the_catalog() -> None:
    for role_code, module_grants in DEFAULT_ROLE_GRANTS.items():
        for module_id, actions in module_grants.items():
            for action in actions:
                code = build_code(module_id, action)
                assert code in CATALOG_CODES, (
                    f"{role_code}: {code} tidak ada di katalog"
                )


def test_catalog_definitions_match_the_code_set() -> None:
    defined = [definition.code for definition in permission_definitions()]
    assert len(defined) == len(set(defined))
    assert set(defined) == set(CATALOG_CODES)


def test_every_default_grant_survives_the_seeder() -> None:
    """Seeding covers every configured grant, so no default role loses access."""
    catalog = {definition.code for definition in permission_definitions()}
    for role_code, module_grants in DEFAULT_ROLE_GRANTS.items():
        codes = set(_granted_codes(module_grants, dict.fromkeys(catalog)))
        if not module_grants:
            assert codes == catalog, role_code
            continue
        expected = {
            build_code(module_id, action)
            for module_id, actions in module_grants.items()
            for action in actions
        }
        assert codes == expected, role_code


# ----------------------------------------------------------------------
# Idempotency of the bootstrap (fake session, nothing is persisted)
# ----------------------------------------------------------------------
def test_roles_are_created_only_for_an_empty_table() -> None:
    session = _FakeSession({Role: []})
    seed_default_roles(session)
    assert [role.code for role in session.added] == [
        code for code, _, _, _ in DEFAULT_ROLES
    ]
    assert session.flush_count == 1
    admin = session.added[0]
    assert admin.hierarchy_level == 1
    assert admin.scope_type == "GLOBAL"


def test_roles_are_not_recreated_when_rows_exist() -> None:
    session = _FakeSession({Role: [SimpleNamespace(id=uuid4())]})
    seed_default_roles(session)
    assert session.added == []
    assert session.flush_count == 0


def test_permissions_add_every_catalog_code_once() -> None:
    catalog = [definition.code for definition in permission_definitions()]
    session = _FakeSession({Permission.code: []})
    seed_permissions(session)
    assert sorted(row.code for row in session.added) == sorted(catalog)
    assert session.flush_count == 1


def test_permissions_add_only_the_missing_codes() -> None:
    catalog = sorted(definition.code for definition in permission_definitions())
    session = _FakeSession({Permission.code: [(catalog[0],)]})
    seed_permissions(session)
    assert sorted(row.code for row in session.added) == catalog[1:]


def test_permissions_never_touch_existing_rows() -> None:
    """Existing codes are kept as-is: seeding only ever inserts."""
    catalog = [definition.code for definition in permission_definitions()]
    session = _FakeSession({Permission.code: [(code,) for code in catalog]})
    seed_permissions(session)
    assert session.added == []
    assert session.flush_count == 0


def test_default_grants_are_skipped_once_configured() -> None:
    """Any existing grant means the matrix is configured: never overwrite."""
    session = _FakeSession({RolePermission: [SimpleNamespace(id=uuid4())]})
    seed_default_role_permissions(session)
    assert session.added == []


def test_default_grants_need_the_permission_catalog_first() -> None:
    session = _FakeSession({RolePermission: [], Permission: []})
    seed_default_role_permissions(session)
    assert session.added == []


def test_admin_gets_the_whole_catalog_and_others_less() -> None:
    catalog = _permission_rows(
        *[definition.code for definition in permission_definitions()]
    )
    role_ids = {code: uuid4() for code, _, _, _ in DEFAULT_ROLES}
    roles = [SimpleNamespace(code=code, id=role_ids[code]) for code in role_ids]
    session = _FakeSession(
        {RolePermission: [], Permission: list(catalog.values()), Role: roles}
    )

    seed_default_role_permissions(session)

    admin_permission_ids = {
        row.permission_id for row in session.added if row.role_id == role_ids["admin"]
    }
    assert admin_permission_ids == {row.id for row in catalog.values()}
    known_ids = {row.id for row in catalog.values()}
    assert {row.permission_id for row in session.added} <= known_ids
    assert len(session.added) > len(admin_permission_ids)


# ----------------------------------------------------------------------
# Callers: seeding shares the read session and is never wrapped in _mutate()
# ----------------------------------------------------------------------
def test_role_manager_logic_seeds_inside_its_read_session() -> None:
    refresh = _method(
        "modules/role_manager/role_manager_logic.py", "RoleLogic", "refresh"
    )
    names = _call_names(refresh)
    assert {
        "seed_default_roles",
        "seed_permissions",
        "seed_default_role_permissions",
    } <= names
    assert "_mutate" not in names


def test_user_manager_logic_seeds_inside_its_read_session() -> None:
    refresh = _method(
        "modules/user_manager/user_manager_logic.py", "UserLogic", "refresh"
    )
    names = _call_names(refresh)
    assert {"seed_default_roles", "seed_permissions"} <= names
    assert "_mutate" not in names


def test_user_editor_seeds_the_catalog_without_mutate() -> None:
    editor = _method(
        "modules/user_manager/user_manager_logic.py", "UserLogic", "load_editor_data"
    )
    names = _call_names(editor)
    assert "seed_permissions" in names
    assert "_mutate" not in names


def test_callers_keep_the_explanatory_comment() -> None:
    """The reason for not using ``_mutate()`` must stay documented."""
    role_source = _source("modules/role_manager/role_manager_logic.py")
    user_source = _source("modules/user_manager/user_manager_logic.py")
    assert "Sengaja TIDAK lewat _mutate()" in role_source
    assert "sengaja tidak lewat _mutate()" in user_source


# ----------------------------------------------------------------------
# Service contract
# ----------------------------------------------------------------------
def test_seed_functions_receive_the_session_first() -> None:
    for function in (
        seed_default_roles,
        seed_permissions,
        seed_default_role_permissions,
    ):
        parameters = list(inspect.signature(function).parameters)
        assert parameters[0] == "session", function.__name__


def test_core_seed_module_is_gone() -> None:
    """Seeding moved to the identity domain; the core façade must not return."""
    assert not (ROOT / "core" / "seed.py").exists()
    assert importlib.util.find_spec("core.seed") is None
