# ---- file: modules/user_manager/user_view.py ----
import flet as ft
from modules.user_manager.user_state import UserState
from modules.user_manager.user_logic import UserLogic

class LoginView(ft.Container):
    def __init__(self, state: UserState, logic: UserLogic):
        super().__init__(expand=True)
        self.state = state
        self.logic = logic
        
        self.expand = True
        self.bgcolor = "#F4F5F7"
        self.alignment = ft.Alignment.CENTER
        self.padding = 20
        
        self.render()

    def render(self) -> None:

        # Kartu User di tengah layar
        user_form = ft.Container(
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

        self.content = user_form

        try:
            self.update()
        except RuntimeError:
            pass