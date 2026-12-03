"""Unit tests for the login snapshot contract (V1).

``LoginState`` must never hold an ORM entity: the login session is closed before
the shell reads the signed-in user (``10-architecture.md`` state rules and the
detached-object rule in ``20-database.md``). These tests need no database: the
session factory used by the logic is replaced with a tiny in-memory stand-in.
"""

from __future__ import annotations

import ast
from contextlib import contextmanager
from dataclasses import FrozenInstanceError, is_dataclass
from pathlib import Path
from types import SimpleNamespace
from typing import Dict, Iterator, List, Optional
from uuid import UUID, uuid4

import pytest
from sqlalchemy.exc import SQLAlchemyError

from core.security import hash_password, verify_password
from model.models import User
from modules.login import login_logic
from modules.login.login_state import (
    NO_ROLE_LEVEL,
    LoginState,
    RoleSnapshot,
    UserSnapshot,
)

PROJECT_ROOT = Path(__file__).resolve().parents[2]
LOGIN_STATE_PATH = PROJECT_ROOT / "modules" / "login" / "login_state.py"

#: Hash computed once: bcrypt is deliberately slow.
OLD_PASSWORD = "Lama12345"
OLD_HASH = hash_password(OLD_PASSWORD)

PASSWORD_CHANGED = "Password berhasil diubah."


# ----------------------------------------------------------------------
# Helpers
# ----------------------------------------------------------------------
class FakeSession:
    """Minimal ``Session`` stand-in that only answers ``get()``."""

    def __init__(self, users: Dict[UUID, object]) -> None:
        self._users = users
        self.requested: List[tuple] = []

    def get(self, model: object, pk: UUID) -> Optional[object]:
        self.requested.append((model, pk))
        return self._users.get(pk)


def install_fake_session(
    monkeypatch: pytest.MonkeyPatch, users: Dict[UUID, object]
) -> List[FakeSession]:
    """Replace ``login_logic.get_db_session`` and expose the sessions used."""
    sessions: List[FakeSession] = []

    @contextmanager
    def _session() -> Iterator[FakeSession]:
        session = FakeSession(users)
        sessions.append(session)
        yield session

    monkeypatch.setattr(login_logic, "get_db_session", _session)
    return sessions


def make_logic(
    state: Optional[LoginState] = None,
    on_login_success: Optional[object] = None,
) -> login_logic.LoginLogic:
    state = state if state is not None else LoginState()
    return login_logic.LoginLogic(
        state=state,
        on_change=lambda: None,
        on_login_success=on_login_success,
    )


def make_snapshot(role: Optional[RoleSnapshot] = None) -> UserSnapshot:
    return UserSnapshot(
        id=uuid4(),
        username="siti",
        full_name="Siti Aminah",
        role_id=uuid4() if role is not None else None,
        role=role,
    )


# ----------------------------------------------------------------------
# (a) the state module stays free of the ORM
# ----------------------------------------------------------------------
def _imports_in(path: Path) -> List[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    modules: List[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            modules.extend(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            modules.append(node.module)
    return modules


def test_login_state_does_not_import_the_orm() -> None:
    """A ``model`` import here is exactly the V1 regression."""
    offending = sorted(
        name
        for name in _imports_in(LOGIN_STATE_PATH)
        if name.split(".")[0] == "model"
    )
    assert offending == [], f"login_state.py masih mengimpor ORM: {offending}"


# ----------------------------------------------------------------------
# (b) UserSnapshot is a plain, immutable value object
# ----------------------------------------------------------------------
def test_user_snapshot_is_a_frozen_dataclass() -> None:
    snapshot = make_snapshot()
    assert is_dataclass(snapshot)
    with pytest.raises(FrozenInstanceError):
        snapshot.username = "lain"  # type: ignore[misc]


def test_user_snapshot_without_role_falls_back_to_no_role_level() -> None:
    snapshot = make_snapshot()
    assert snapshot.role_name == ""
    assert snapshot.role_hierarchy_level == NO_ROLE_LEVEL
    assert snapshot.role_id is None


def test_user_snapshot_exposes_role_and_display_name() -> None:
    role = RoleSnapshot(name="Admin Cabang", hierarchy_level=2, scope_type="BRANCH")
    snapshot = make_snapshot(role=role)
    assert snapshot.role_name == "Admin Cabang"
    assert snapshot.role_hierarchy_level == 2
    assert snapshot.display_name == "Siti Aminah"
    # Callers that read ``user.__dict__['role']`` keep working.
    assert snapshot.__dict__["role"] is role


def test_display_name_falls_back_to_username_when_full_name_is_empty() -> None:
    snapshot = UserSnapshot(id=uuid4(), username="siti", full_name="")
    assert snapshot.display_name == "siti"



# ----------------------------------------------------------------------
# (c) LoginState derives the header identity from the snapshot
# ----------------------------------------------------------------------
def test_state_identity_is_empty_while_signed_out() -> None:
    state = LoginState()
    assert state.authenticated_user is None
    assert state.authenticated_user_name == ""
    assert state.authenticated_role_name == ""


def test_state_identity_reads_the_snapshot() -> None:
    state = LoginState()
    state.authenticated_user = make_snapshot(
        role=RoleSnapshot(name="Admin Cabang", hierarchy_level=2)
    )
    assert state.authenticated_user_name == "Siti Aminah"
    assert state.authenticated_role_name == "Admin Cabang"


# ----------------------------------------------------------------------
# (d) the builder copies every field the shell reads
# ----------------------------------------------------------------------
def test_build_user_snapshot_copies_the_shell_fields() -> None:
    role_id = uuid4()
    orm_user = SimpleNamespace(
        id=uuid4(),
        username="siti",
        full_name="Siti Aminah",
        role_id=role_id,
        role=SimpleNamespace(
            name="Admin Cabang", hierarchy_level=2, scope_type="BRANCH"
        ),
        is_superadmin=True,
        is_superuser=False,
    )

    snapshot = login_logic.build_user_snapshot(orm_user)

    assert isinstance(snapshot, UserSnapshot)
    assert snapshot.id == orm_user.id
    assert snapshot.username == "siti"
    assert snapshot.full_name == "Siti Aminah"
    assert snapshot.role_id == role_id
    assert snapshot.is_superadmin is True
    assert snapshot.is_superuser is False
    assert snapshot.role == RoleSnapshot(
        name="Admin Cabang", hierarchy_level=2, scope_type="BRANCH"
    )


def test_build_user_snapshot_handles_a_user_without_role() -> None:
    orm_user = SimpleNamespace(
        id=uuid4(),
        username="siti",
        full_name="Siti Aminah",
        role_id=None,
        role=None,
        is_superadmin=False,
        is_superuser=False,
    )

    snapshot = login_logic.build_user_snapshot(orm_user)

    assert snapshot.role is None
    assert snapshot.role_name == ""
    assert snapshot.role_hierarchy_level == NO_ROLE_LEVEL


# ----------------------------------------------------------------------
# (e) handle_login stores the snapshot, never the ORM entity
# ----------------------------------------------------------------------
def test_handle_login_stores_a_snapshot(monkeypatch: pytest.MonkeyPatch) -> None:
    state = LoginState(username="siti", password="Rahasia123")
    delivered: List[UserSnapshot] = []
    logic = make_logic(state, on_login_success=delivered.append)
    snapshot = make_snapshot(
        role=RoleSnapshot(name="Admin Cabang", hierarchy_level=2)
    )
    monkeypatch.setattr(logic, "_authenticate", lambda *_: snapshot)

    logic.handle_login()

    assert state.authenticated_user is snapshot
    assert isinstance(state.authenticated_user, UserSnapshot)
    assert state.authenticated_user_name == "Siti Aminah"
    assert state.authenticated_role_name == "Admin Cabang"
    assert state.password == "", "password mentah harus dibersihkan"
    assert state.is_loading is False
    assert delivered == [snapshot], "shell harus menerima snapshot, bukan ORM"


def test_handle_login_requires_both_fields(monkeypatch: pytest.MonkeyPatch) -> None:
    state = LoginState(username="", password="")
    logic = make_logic(state)

    def _must_not_run(*_: object) -> None:
        raise AssertionError("_authenticate tidak boleh dipanggil")

    monkeypatch.setattr(logic, "_authenticate", _must_not_run)

    logic.handle_login()

    assert state.error_message == "Username dan password wajib diisi!"
    assert state.authenticated_user is None


def test_handle_login_reports_bad_credentials(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    state = LoginState(username="siti", password="salah")
    logic = make_logic(state)
    monkeypatch.setattr(logic, "_authenticate", lambda *_: None)

    logic.handle_login()

    assert state.error_message == "Username atau password salah!"
    assert state.authenticated_user is None


def test_handle_login_maps_database_errors(monkeypatch: pytest.MonkeyPatch) -> None:
    state = LoginState(username="siti", password="Rahasia123")
    logic = make_logic(state)

    def _boom(*_: object) -> None:
        raise SQLAlchemyError("db down")

    monkeypatch.setattr(logic, "_authenticate", _boom)

    logic.handle_login()

    assert "database" in state.error_message.lower()
    assert state.is_loading is False
    assert state.authenticated_user is None


def test_handle_logout_clears_the_snapshot() -> None:
    state = LoginState(
        username="siti",
        password="Rahasia123",
        authenticated_user=make_snapshot(),
    )
    logic = make_logic(state)

    logic.handle_logout()

    assert state.authenticated_user is None
    assert state.authenticated_user_name == ""
    assert state.authenticated_role_name == ""
    assert state.username == ""
    assert state.password == ""



# ----------------------------------------------------------------------
# (f) change_password works from the snapshot id, in its own session
# ----------------------------------------------------------------------
def test_change_password_requires_a_signed_in_user() -> None:
    logic = make_logic(LoginState())
    message = logic.change_password(OLD_PASSWORD, "Baru12345", "Baru12345")
    assert message == "Sesi login tidak ditemukan. Silakan login kembali."


def test_change_password_uses_the_snapshot_id(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    snapshot = make_snapshot(
        role=RoleSnapshot(name="Admin Cabang", hierarchy_level=2)
    )
    db_user = SimpleNamespace(hashed_password=OLD_HASH)
    sessions = install_fake_session(monkeypatch, {snapshot.id: db_user})
    state = LoginState(authenticated_user=snapshot)
    logic = make_logic(state)

    result = logic.change_password(OLD_PASSWORD, "Baru12345", "Baru12345")

    assert result is None
    assert state.success_message == PASSWORD_CHANGED
    assert state.error_message == ""
    assert sessions[0].requested == [(User, snapshot.id)]
    assert verify_password("Baru12345", db_user.hashed_password)


def test_change_password_rejects_a_wrong_current_password(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    snapshot = make_snapshot()
    db_user = SimpleNamespace(hashed_password=OLD_HASH)
    install_fake_session(monkeypatch, {snapshot.id: db_user})
    state = LoginState(authenticated_user=snapshot)
    logic = make_logic(state)

    result = logic.change_password("Salah12345", "Baru12345", "Baru12345")

    assert result == "Password saat ini salah."
    assert db_user.hashed_password == OLD_HASH, "hash tidak boleh berubah"


@pytest.mark.parametrize(
    ("current", "new", "confirm", "expected"),
    [
        ("", "", "", "Semua kolom password wajib diisi."),
        (
            OLD_PASSWORD,
            "Baru12345",
            "Beda12345",
            "Konfirmasi password baru tidak cocok.",
        ),
        (OLD_PASSWORD, "pendek", "pendek", "Password baru minimal 8 karakter."),
        (
            OLD_PASSWORD,
            OLD_PASSWORD,
            OLD_PASSWORD,
            "Password baru harus berbeda dari password lama.",
        ),
    ],
)
def test_change_password_validates_input_before_touching_the_database(
    monkeypatch: pytest.MonkeyPatch,
    current: str,
    new: str,
    confirm: str,
    expected: str,
) -> None:
    sessions = install_fake_session(monkeypatch, {})
    state = LoginState(authenticated_user=make_snapshot())
    logic = make_logic(state)

    result = logic.change_password(current, new, confirm)

    assert result == expected
    assert sessions == [], "validasi gagal tidak boleh membuka session"
