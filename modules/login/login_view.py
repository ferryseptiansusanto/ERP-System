# ---- file: modules/login/login_view.py ----
import flet as ft
from core.theme import AppColors
from modules.login.login_state import LoginState
from modules.login.login_logic import LoginLogic

class LoginView(ft.Container):
    def __init__(self, state: LoginState, logic: LoginLogic):
        super().__init__(expand=True)
        self.state = state
        self.logic = logic
        
        self.expand = True
        self.bgcolor = AppColors.PAGE_BG
        self.alignment = ft.Alignment.CENTER
        self.padding = 20
        
        self.render()

    def render(self) -> None:
        # Pesan error jika login gagal
        error_banner = (
            ft.Container(
                bgcolor=AppColors.ERROR_BG,
                border=ft.Border.all(1, AppColors.ERROR_BORDER),
                border_radius=6,
                padding=10,
                content=ft.Row([
                    ft.Icon(ft.Icons.ERROR_OUTLINE, color=AppColors.ERROR, size=18),
                    ft.Text(self.state.error_message, color=AppColors.ERROR, size=12, expand=True),
                ], spacing=8)
            )
            if self.state.error_message
            else ft.Container()
        )

        # Kartu Login di tengah layar
        login_card = ft.Container(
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
                    # Header Logo & Judul
                    ft.Column(
                        horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                        spacing=6,
                        controls=[
                            ft.Icon(ft.Icons.LOCK_PERSON_ROUNDED, size=48, color=AppColors.PRIMARY_DARK),
                            ft.Text("Masuk ke Sistem", size=22, weight=ft.FontWeight.BOLD, color=AppColors.TEXT_PRIMARY),
                            ft.Text("Silakan masukkan kredensial akun Anda", size=12, color=AppColors.TEXT_MUTED),
                        ]
                    ),
                    ft.Divider(height=10, color=AppColors.DIVIDER),
                    
                    error_banner,
                    
                    # Input Username
                    ft.TextField(
                        label="Username",
                        value=self.state.username,
                        color=AppColors.TEXT_PRIMARY,
                        prefix_icon=ft.Icons.PERSON_OUTLINE,
                        border=ft.OutlineInputBorder(),
                        disabled=self.state.is_loading,
                        on_change=lambda e: self.logic.set_username(e.control.value),
                        on_submit=lambda _: self.logic.handle_login(),
                    ),
                    
                    # Input Password
                    ft.TextField(
                        label="Password",
                        value=self.state.password,
                        color=AppColors.TEXT_PRIMARY,
                        password=True,
                        can_reveal_password=True,
                        prefix_icon=ft.Icons.LOCK_OUTLINE,
                        border=ft.OutlineInputBorder(),
                        disabled=self.state.is_loading,
                        on_change=lambda e: self.logic.set_password(e.control.value),
                        on_submit=lambda _: self.logic.handle_login(),
                    ),
                    
                    # Opsi Ingat Saya
                    ft.Row(
                        alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                        controls=[
                            ft.Checkbox(
                                label="Ingat saya",
                                value=self.state.remember_me,
                                label_style=ft.TextStyle(color=AppColors.TEXT_PRIMARY),
                                disabled=self.state.is_loading,
                                on_change=lambda e: self.logic.toggle_remember_me(e.control.value),
                            ),
                        ]
                    ),
                    
                    # Tombol Login (Flet v1.x menggunakan ft.Button)
                    ft.Button(
                        content=ft.Text(
                            "Memproses..." if self.state.is_loading else "Login",
                            size=14,
                            weight=ft.FontWeight.BOLD,
                        ),
                        bgcolor=AppColors.PRIMARY_DARK,
                        color=AppColors.TEXT_ON_DARK,
                        height=45,
                        disabled=self.state.is_loading,
                        on_click=lambda _: self.logic.handle_login(),
                    ),
                ]
            )
        )

        self.content = login_card

        try:
            self.update()
        except RuntimeError:
            pass