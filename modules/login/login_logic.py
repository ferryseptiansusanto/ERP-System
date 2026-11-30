from __future__ import annotations

import logging
from typing import Callable, Optional

from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import joinedload

from core.database import get_db_session
from core.security import hash_password, verify_password
from model.models import User
from modules.login.login_state import LoginState

logger = logging.getLogger(__name__)

MIN_PASSWORD_LENGTH = 8


class LoginLogic:
    def __init__(
        self,
        state: LoginState,
        on_change: Callable[[], None],
        on_login_success: Optional[Callable[[User], None]] = None,
    ) -> None:
        self.state = state
        self.on_change = on_change
        self.on_login_success = on_login_success

    def set_username(self, value: str) -> None:
        self.state.username = value.strip()
        if self.state.error_message:
            self.state.error_message = ""
            self.on_change()

    def set_password(self, value: str) -> None:
        self.state.password = value
        if self.state.error_message:
            self.state.error_message = ""
            self.on_change()

    def toggle_remember_me(self, value: bool) -> None:
        self.state.remember_me = value
        self.on_change()

    def handle_login(self) -> None:
        # 1. Validate empty input.
        if not self.state.username or not self.state.password:
            self.state.error_message = "Username dan password wajib diisi!"
            self.on_change()
            return

        # 2. Set loading status.
        self.state.is_loading = True
        self.state.error_message = ""
        self.on_change()

        # 3. Check credentials against the database.
        try:
            user = self._authenticate(self.state.username, self.state.password)
        except SQLAlchemyError:
            logger.exception("Login failed because the database is unreachable")
            self.state.is_loading = False
            self.state.error_message = (
                "Tidak dapat terhubung ke database. Silakan coba lagi."
            )
            self.on_change()
            return

        self.state.is_loading = False

        if user:
            self.state.authenticated_user = user
            self.state.authenticated_user_name = user.full_name or user.username
            self.state.authenticated_role_name = (
                user.role.name if user.role else ""
            )
            self.state.password = ""  # Clear plain password from memory.
            self.on_change()

            # Notify the coordinator/root about the successful login.
            if self.on_login_success:
                self.on_login_success(user)
        else:
            self.state.error_message = "Username atau password salah!"
            self.on_change()

    def handle_logout(self) -> None:
        """Forget the signed-in user and every credential held in memory."""
        self.state.authenticated_user = None
        self.state.authenticated_user_name = ""
        self.state.authenticated_role_name = ""
        self.state.username = ""
        self.state.password = ""
        self.state.error_message = ""
        self.state.is_loading = False
        self.on_change()

    def change_password(
        self,
        current_password: str,
        new_password: str,
        confirm_password: str,
    ) -> None:
        """Change the password of the signed-in user.

        Raises:
            ValueError: when the input is incomplete or the current password
                does not match the stored hash.
        """
        user = self.state.authenticated_user
        if user is None:
            raise ValueError("Sesi login tidak ditemukan. Silakan login kembali.")

        current_password = current_password or ""
        new_password = new_password or ""
        confirm_password = confirm_password or ""

        if not current_password or not new_password or not confirm_password:
            raise ValueError("Semua kolom password wajib diisi.")
        if new_password != confirm_password:
            raise ValueError("Konfirmasi password baru tidak cocok.")
        if len(new_password) < MIN_PASSWORD_LENGTH:
            raise ValueError(
                f"Password baru minimal {MIN_PASSWORD_LENGTH} karakter."
            )
        if new_password == current_password:
            raise ValueError("Password baru harus berbeda dari password lama.")

        with get_db_session() as session:
            db_user = session.get(User, user.id)
            if db_user is None:
                raise ValueError("User tidak ditemukan.")
            if not verify_password(current_password, db_user.hashed_password):
                raise ValueError("Password saat ini salah.")
            db_user.hashed_password = hash_password(new_password)

    def _authenticate(self, username: str, password: str) -> Optional[User]:
        with get_db_session() as session:
            # Eager-load the role so the shell can show it after the session
            # is closed.
            user = (
                session.query(User)
                .options(joinedload(User.role))
                .filter(User.username == username)
                .first()
            )
            if user is None:
                return None
            if not user.is_active or not verify_password(
                password, user.hashed_password
            ):
                return None
            return user
