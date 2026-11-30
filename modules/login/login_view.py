# ---- file: modules/login/login_view.py ----
import flet as ft
from core.theme import AppColors
from modules.login.login_state import LoginState
from modules.login.login_logic import LoginLogic


class LoginView(ft.Container):
    def __init__(self, state: LoginState, logic: LoginLogic) -> None:
        super().__init__(expand=True)
        self.state = state
        self.logic = logic

        self.expand = True
        self.bgcolor = AppColors.PAGE_BG
        self.alignment = ft.Alignment.CENTER
        self.padding = 20

        # Build the controls once so state changes never replace the focused
        # text field while the user is typing.
        self._error_text = ft.Text("", color=AppColors.ERROR, size=12, expand=True)
        self._error_banner = ft.Container(
            bgcolor=AppColors.ERROR_BG,
            border=ft.Border.all(1, AppColors.ERROR_BORDER),
            border_radius=6,
            padding=10,
            visible=False,
            content=ft.Row(
                [
                    ft.Icon(ft.Icons.ERROR_OUTLINE, color=AppColors.ERROR, size=18),
                    self._error_text,
                ],
                spacing=8,
            ),
        )

        self._username_field = ft.TextField(
            label="Username",
            color=AppColors.TEXT_PRIMARY,
            prefix_icon=ft.Icons.PERSON_OUTLINE,
            border=ft.OutlineInputBorder(),
            on_change=lambda e: self.logic.set_username(e.control.value),
            on_submit=lambda _: self.logic.handle_login(),
        )
        self._password_field = ft.TextField(
            label="Password",
            color=AppColors.TEXT_PRIMARY,
            password=True,
            can_reveal_password=True,
            prefix_icon=ft.Icons.LOCK_OUTLINE,
            border=ft.OutlineInputBorder(),
            on_change=lambda e: self.logic.set_password(e.control.value),
            on_submit=lambda _: self.logic.handle_login(),
        )
        self._remember_checkbox = ft.Checkbox(
            label="Ingat saya",
            label_style=ft.TextStyle(color=AppColors.TEXT_PRIMARY),
            on_change=lambda e: self.logic.toggle_remember_me(e.control.value),
        )
        self._login_button_text = ft.Text("Login", size=14, weight=ft.FontWeight.BOLD)
        self._login_button = ft.Button(
            content=self._login_button_text,
            bgcolor=AppColors.PRIMARY_DARK,
            color=AppColors.TEXT_ON_DARK,
            height=45,
            on_click=lambda _: self.logic.handle_login(),
        )

        # Login-only options. Everything else (menus, sidebars) stays hidden
        # until authentication succeeds.
        self._forgot_username_button = ft.TextButton(
            content=ft.Text("Lupa username?", size=12),
            on_click=lambda _: self._show_recovery_dialog("username"),
        )
        self._forgot_password_button = ft.TextButton(
            content=ft.Text("Lupa password?", size=12),
            on_click=lambda _: self._show_recovery_dialog("password"),
        )

        self.content = ft.Container(
            width=400,
            bgcolor=AppColors.CARD_BG,
            border_radius=12,
            padding=32,
            border=ft.Border.all(1, AppColors.CARD_BORDER),
            shadow=ft.BoxShadow(
                spread_radius=1,
                blur_radius=15,
                color=ft.Colors.with_opacity(0.08, ft.Colors.BLACK),
                offset=ft.Offset(0, 4),
            ),
            content=ft.Column(
                tight=True,
                spacing=18,
                horizontal_alignment=ft.CrossAxisAlignment.STRETCH,
                controls=[
                    ft.Column(
                        horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                        spacing=6,
                        controls=[
                            ft.Icon(
                                ft.Icons.LOCK_PERSON_ROUNDED,
                                size=48,
                                color=AppColors.PRIMARY_DARK,
                            ),
                            ft.Text(
                                "Masuk ke Sistem",
                                size=22,
                                weight=ft.FontWeight.BOLD,
                                color=AppColors.TEXT_PRIMARY,
                            ),
                            ft.Text(
                                "Silakan masukkan kredensial akun Anda",
                                size=12,
                                color=AppColors.TEXT_MUTED,
                            ),
                        ],
                    ),
                    ft.Divider(height=10, color=AppColors.DIVIDER),
                    self._error_banner,
                    self._username_field,
                    self._password_field,
                    ft.Row(
                        alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                        controls=[self._remember_checkbox],
                    ),
                    self._login_button,
                    ft.Divider(height=10, color=AppColors.DIVIDER),
                    ft.Row(
                        alignment=ft.MainAxisAlignment.CENTER,
                        spacing=0,
                        controls=[
                            self._forgot_username_button,
                            self._forgot_password_button,
                        ],
                    ),
                ],
            ),
        )

        self.render()

    def update_from_state(self, state: LoginState) -> None:
        """Apply the latest login state and refresh the form."""
        self.state = state
        self.render()

    def _show_recovery_dialog(self, kind: str) -> None:
        """Explain how to recover the username or password."""
        page = self.page
        if page is None:
            return

        if kind == "username":
            title = "Lupa Username"
            message = (
                "Username tidak dapat dikirim otomatis. Hubungi administrator "
                "sistem untuk mendapatkan username akun Anda."
            )
        else:
            title = "Lupa Password"
            message = (
                "Hubungi administrator sistem untuk mereset password akun "
                "Anda, lalu masuk kembali dengan password baru."
            )

        page.show_dialog(
            ft.AlertDialog(
                modal=True,
                title=ft.Text(title, color=AppColors.TEXT_PRIMARY),
                content=ft.Text(message, size=13, color=AppColors.TEXT_SECONDARY),
                actions=[
                    ft.TextButton(
                        content=ft.Text("Tutup"),
                        on_click=lambda _: page.pop_dialog(),
                    )
                ],
            )
        )

    def render(self) -> None:
        self._error_text.value = self.state.error_message
        self._error_banner.visible = bool(self.state.error_message)

        is_loading = self.state.is_loading
        self._username_field.disabled = is_loading
        self._password_field.disabled = is_loading
        self._remember_checkbox.disabled = is_loading
        self._login_button.disabled = is_loading
        self._forgot_username_button.disabled = is_loading
        self._forgot_password_button.disabled = is_loading
        self._login_button_text.value = "Memproses..." if is_loading else "Login"
        self._remember_checkbox.value = self.state.remember_me

        # Only push programmatic changes (e.g. the password cleared after a
        # successful login) so typing is never interrupted.
        if self._username_field.value != self.state.username:
            self._username_field.value = self.state.username
        if self._password_field.value != self.state.password:
            self._password_field.value = self.state.password

        try:
            self.update()
        except RuntimeError:
            pass