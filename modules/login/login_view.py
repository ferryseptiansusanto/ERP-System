# ---- file: modules/login/login_view.py ----
import flet as ft
from modules.login.login_state import LoginState
from modules.login.login_logic import LoginLogic

class LoginView(ft.Container):
    def __init__(self, state: LoginState, logic: LoginLogic):
        super().__init__(expand=True)
        self.state = state
        self.logic = logic
        
        self.expand = True
        self.bgcolor = "#F4F5F7"
        self.alignment = ft.Alignment.CENTER
        self.padding = 20
        
        self.render()

    def render(self) -> None:
        # Pesan error jika login gagal
        error_banner = (
            ft.Container(
                bgcolor=ft.Colors.RED_50,
                border=ft.Border.all(1, ft.Colors.RED_300),
                border_radius=6,
                padding=10,
                content=ft.Row([
                    ft.Icon(ft.Icons.ERROR_OUTLINE, color=ft.Colors.RED_700, size=18),
                    ft.Text(self.state.error_message, color=ft.Colors.RED_700, size=12, expand=True),
                ], spacing=8)
            )
            if self.state.error_message
            else ft.Container()
        )

        # Kartu Login di tengah layar
        login_card = ft.Container(
            width=400,
            bgcolor=ft.Colors.WHITE,
            border_radius=12,
            padding=32,
            border=ft.Border.all(1, ft.Colors.GREY_300),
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
                            ft.Icon(ft.Icons.LOCK_PERSON_ROUNDED, size=48, color="#1E88E5"),
                            ft.Text("Masuk ke Sistem", size=22, weight=ft.FontWeight.BOLD, color=ft.Colors.BLACK_87),
                            ft.Text("Silakan masukkan kredensial akun Anda", size=12, color=ft.Colors.GREY_600),
                        ]
                    ),
                    ft.Divider(height=10, color=ft.Colors.GREY_200),
                    
                    error_banner,
                    
                    # Input Username
                    ft.TextField(
                        label="Username",
                        value=self.state.username,
                        color=ft.Colors.BLACK_87,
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
                        color=ft.Colors.BLACK_87,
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
                                label_style=ft.TextStyle(color=ft.Colors.BLACK_87),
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
                        bgcolor="#1E88E5",
                        color=ft.Colors.WHITE,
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