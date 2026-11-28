from __future__ import annotations

import logging
from typing import Callable, Optional

from core.database import get_db_session
from core.security import verify_password
from model.models import User
from modules.login.login_state import LoginState

logger = logging.getLogger(__name__)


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
        user = self._authenticate(self.state.username, self.state.password)
        self.state.is_loading = False

        if user:
            self.state.authenticated_user = user
            self.state.password = ""  # Clear plain password from memory.
            self.on_change()

            # Notify the coordinator/root about the successful login.
            if self.on_login_success:
                self.on_login_success(user)
        else:
            self.state.error_message = "Username atau password salah!"
            self.on_change()

    def _authenticate(self, username: str, password: str) -> Optional[User]:
        with get_db_session() as session:
            user = session.query(User).filter(User.username == username).first()
            if user is None:
                return None
            if not user.is_active or not verify_password(
                password, user.hashed_password
            ):
                return None
            return user
