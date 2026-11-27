from typing import Callable, Optional
from model.models import db, User
from modules.login.login_state import LoginState


class LoginLogic:
    def __init__(
        self,
        state: LoginState,
        on_change: Callable[[], None],
        on_login_success: Optional[Callable[[User], None]] = None,
    ):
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
        # 1. Validasi input kosong
        if not self.state.username or not self.state.password:
            self.state.error_message = "Username dan password wajib diisi!"
            self.on_change()
            return

        # 2. Set status loading
        self.state.is_loading = True
        self.state.error_message = ""
        self.on_change()

        # 3. Cek kredensial ke database ORM
        user = db.authenticate_user(self.state.username, self.state.password)
        self.state.is_loading = False

        if user:
            self.state.authenticated_user = user
            self.state.password = ""  # Bersihkan password di RAM demi keamanan
            self.on_change()

            # Beri tahu Coordinator/Root bahwa login sukses beserta data User-nya
            if self.on_login_success:
                self.on_login_success(user)
        else:
            self.state.error_message = "Username atau password salah!"
            self.on_change()