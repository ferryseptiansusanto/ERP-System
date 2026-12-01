from __future__ import annotations

import logging
from typing import Callable, Optional

from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session, joinedload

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
    ) -> Optional[str]:
        """Change the password of the signed-in user.

        The write goes through :meth:`_mutate`, so it shares the same
        transaction/error-mapping contract as every other module's logic.

        Returns:
            ``None`` when the password was changed, otherwise the message that
            explains why it was not (shown inline by the dialog).
        """
        user = self.state.authenticated_user
        if user is None:
            return "Sesi login tidak ditemukan. Silakan login kembali."

        current_password = current_password or ""
        new_password = new_password or ""
        confirm_password = confirm_password or ""

        if not current_password or not new_password or not confirm_password:
            return "Semua kolom password wajib diisi."
        if new_password != confirm_password:
            return "Konfirmasi password baru tidak cocok."
        if len(new_password) < MIN_PASSWORD_LENGTH:
            return f"Password baru minimal {MIN_PASSWORD_LENGTH} karakter."
        if new_password == current_password:
            return "Password baru harus berbeda dari password lama."

        def mutate(session: Session) -> None:
            db_user = session.get(User, user.id)
            if db_user is None:
                raise ValueError("User tidak ditemukan.")
            if not verify_password(current_password, db_user.hashed_password):
                raise ValueError("Password saat ini salah.")
            db_user.hashed_password = hash_password(new_password)

        if self._mutate(mutate, "Password berhasil diubah."):
            return None
        return self.state.error_message or "Password gagal diubah."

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

    # ------------------------------------------------------------------
    # Mutation wrapper (transaction + messaging)
    # ------------------------------------------------------------------
    def _mutate(
        self, operation: Callable[[Session], None], success_message: str
    ) -> bool:
        """Run ``operation`` in one transaction and map errors to the state.

        Same contract as the other ``*_logic.py`` wrappers (``10-architecture.md``).
        The only difference: login has no collection to reload, so
        :meth:`refresh` just repaints the form.

        Returns:
            ``True`` when the operation was committed, ``False`` otherwise.
        """
        self.state.error_message = ""
        self.state.success_message = ""
        try:
            with get_db_session() as session:
                operation(session)
        except ValueError as exc:
            self.state.error_message = str(exc)
            logger.warning("Login operation rejected: %s", exc)
        except IntegrityError as exc:
            self.state.error_message = (
                "Data duplikat atau melanggar aturan integritas."
            )
            logger.warning("Login operation integrity error: %s", exc)
        except Exception:
            logger.exception("Unexpected error during login operation")
            self.state.error_message = "Terjadi kesalahan tak terduga."
        else:
            self.state.success_message = success_message
        self.refresh()
        return not self.state.error_message

    def refresh(self) -> None:
        """Repaint the login form (there is no list to reload)."""
        if self.on_change:
            self.on_change()
