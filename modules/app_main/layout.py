# ---- file: layout.py ----
from __future__ import annotations

from typing import Callable, Optional

import flet as ft

from core.theme import AppColors

# Action keys emitted by the account dropdown.
ACTION_CHANGE_PASSWORD = "change_password"
ACTION_LOGOUT = "logout"


class TopBar(ft.Container):
    """Top application bar with the signed-in user's account chip dropdown."""

    def __init__(
        self,
        on_user_menu_action: Optional[Callable[[str], None]] = None,
        fallback_name: str = "",
    ) -> None:
        self._on_user_menu_action = on_user_menu_action
        self._fallback_name = fallback_name

        self._avatar_text = ft.Text(
            self._initials(fallback_name), size=11, color=AppColors.TEXT_ON_DARK
        )
        # Shows the full name of the signed-in user.
        self._user_label = ft.Text(
            fallback_name,
            size=12,
            weight=ft.FontWeight.W_500,
            color=AppColors.TEXT_ON_DARK,
            overflow=ft.TextOverflow.ELLIPSIS,
            max_lines=1,
        )

        super().__init__(
            bgcolor=AppColors.DARK_SURFACE,
            padding=ft.Padding.symmetric(horizontal=15, vertical=8),
            content=ft.Row(
                alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                controls=[
                    ft.Row(
                        spacing=2,
                        controls=[
                            ft.Icon(
                                ft.Icons.ALL_INCLUSIVE,
                                color=AppColors.TEXT_ON_DARK,
                                size=24,
                            ),
                            ft.Text(
                                "accurate",
                                size=18,
                                weight=ft.FontWeight.BOLD,
                                color=AppColors.TEXT_ON_DARK,
                            ),
                            ft.Text(
                                "online",
                                size=12,
                                color=AppColors.SUCCESS_ON_DARK,
                                weight=ft.FontWeight.BOLD,
                            ),
                        ],
                    ),
                    ft.Row(
                        spacing=5,
                        controls=[
                            ft.IconButton(
                                icon=ft.Icons.SEARCH,
                                icon_color=AppColors.TEXT_ON_DARK_MUTED,
                                icon_size=18,
                            ),
                            ft.IconButton(
                                icon=ft.Icons.HELP_OUTLINE,
                                icon_color=AppColors.TEXT_ON_DARK_MUTED,
                                icon_size=18,
                            ),
                            ft.IconButton(
                                icon=ft.Icons.NOTIFICATIONS_OUTLINED,
                                icon_color=AppColors.TEXT_ON_DARK_MUTED,
                                icon_size=18,
                            ),
                            self._build_account_control(),
                        ],
                    ),
                ],
            ),
        )

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------
    def set_user(self, user_name: str, role_name: str = "") -> None:
        """Show the signed-in user's full name in the account chip."""
        identity = user_name or self._fallback_name
        self._user_label.value = identity
        self._avatar_text.value = self._initials(identity)
        tooltip = f"{identity} - {role_name}" if role_name else identity
        self._account_control.tooltip = tooltip
        try:
            self.update()
        except RuntimeError:
            pass

    # ------------------------------------------------------------------
    # Builders
    # ------------------------------------------------------------------
    def _build_account_control(self) -> ft.Control:
        chip = ft.Container(
            bgcolor=AppColors.HEADER_CHIP_BG,
            padding=ft.Padding.symmetric(horizontal=10, vertical=4),
            border_radius=15,
            content=ft.Row(
                spacing=8,
                controls=[
                    ft.CircleAvatar(
                        content=self._avatar_text,
                        radius=12,
                        bgcolor=AppColors.PRIMARY,
                    ),
                    self._user_label,
                    ft.Icon(
                        ft.Icons.ARROW_DROP_DOWN,
                        size=18,
                        color=AppColors.TEXT_ON_DARK_MUTED,
                    ),
                ],
            ),
        )

        if not callable(self._on_user_menu_action):
            self._account_control = chip
            return chip

        self._account_control = ft.PopupMenuButton(
            content=chip,
            padding=0,
            tooltip=self._fallback_name,
            items=[
                ft.PopupMenuItem(
                    content=ft.Text("Ubah Password", size=13),
                    icon=ft.Icons.KEY_OUTLINED,
                    on_click=lambda _: self._emit(ACTION_CHANGE_PASSWORD),
                ),
                ft.PopupMenuItem(
                    content=ft.Text("Logout", size=13),
                    icon=ft.Icons.LOGOUT,
                    on_click=lambda _: self._emit(ACTION_LOGOUT),
                ),
            ],
        )
        return self._account_control

    def _emit(self, action: str) -> None:
        if callable(self._on_user_menu_action):
            self._on_user_menu_action(action)

    @staticmethod
    def _initials(name: str) -> str:
        words = [w for w in (name or "").split() if w]
        if len(words) >= 2:
            return (words[0][0] + words[1][0]).upper()
        return words[0][:2].upper() if words else "?"


def layout_top(
    on_user_menu_action: Optional[Callable[[str], None]] = None,
) -> TopBar:
    """Build the top bar; the chip shows the logged-in user's full name."""
    return TopBar(on_user_menu_action=on_user_menu_action)


def layout_header(on_dashboard_click=None):
    # 2. Sub-Header Tab Bar
    tab_header = ft.Container(
        bgcolor=AppColors.CARD_BG,
        padding=ft.Padding.symmetric(horizontal=15, vertical=8),
        border=ft.Border.only(bottom=ft.border.BorderSide(1, AppColors.CARD_BORDER)),
        content=ft.Row([
            ft.Row([
                ft.TextButton(
                    content=ft.Text(
                        "Dashboard", color=AppColors.TEXT_SECONDARY, size=13
                    ),
                    on_click=(
                        (lambda _: on_dashboard_click())
                        if callable(on_dashboard_click)
                        else None
                    ),
                ),
                ft.Container(
                    bgcolor=AppColors.ACCENT,
                    padding=ft.Padding.symmetric(horizontal=12, vertical=6),
                    border_radius=4,
                    content=ft.Text("Persiapan Data Perusahaan", color=AppColors.TEXT_ON_DARK, size=12, weight=ft.FontWeight.BOLD)
                )
            ], spacing=10)
        ])
    )

    return tab_header

def left_panel():
    # 3. Konten Panel Kiri (Ilustrasi / Sambutan)
    left_panel = ft.Container(
        bgcolor=AppColors.CARD_BG,
        border_radius=8,
        padding=20,
        expand=1,
        border=ft.Border.all(1, AppColors.CARD_BORDER),
        content=ft.Column(
            horizontal_alignment=ft.CrossAxisAlignment.CENTER,
            alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
            controls=[
                ft.Container(
                    height=200,
                    alignment=ft.alignment.Alignment(0, 0),
                    content=ft.Column([
                        ft.Icon(ft.Icons.AUTO_GRAPH, size=70, color=AppColors.ACCENT_SOFT),
                        ft.Text("Area Ilustrasi / Grafik", size=14, color=AppColors.TEXT_MUTED, weight=ft.FontWeight.W_500)
                    ], horizontal_alignment=ft.CrossAxisAlignment.CENTER)
                ),
                ft.Column([
                    ft.Text("Selamat Datang di Aplikasi", size=18, weight=ft.FontWeight.BOLD, color=AppColors.TEXT_PRIMARY),
                    ft.Container(height=8),
                    ft.Text(
                        "Area ini digunakan untuk menampilkan informasi ringkas, panduan, "
                        "atau deskripsi modul yang sedang aktif di sebelah kanan.",
                        size=12,
                        color=AppColors.TEXT_SECONDARY,
                        text_align=ft.TextAlign.CENTER
                    ),
                ], horizontal_alignment=ft.CrossAxisAlignment.CENTER),
                ft.Row([
                    ft.Button(content=ft.Text("Tombol Aksi 1", size=12), bgcolor=AppColors.PRIMARY, color=AppColors.TEXT_ON_DARK, expand=True),
                    ft.Button(content=ft.Text("Tombol Aksi 2", size=12), bgcolor=AppColors.ACTIVE_BG, color=AppColors.TEXT_ON_DARK, expand=True),
                ], spacing=10)
            ]
        )
    )

    return left_panel

def right_panel():
    # 4. Konten Panel Kanan (Area Kotak-kotak / List Layout)
    right_panel = ft.Container(
        bgcolor=AppColors.CARD_BG,
        border_radius=8,
        padding=20,
        expand=1,
        border=ft.Border.all(1, AppColors.CARD_BORDER),
        content=ft.Column([
            ft.Text("Area Daftar / Konten Utama", size=15, weight=ft.FontWeight.BOLD, color=AppColors.TEXT_PRIMARY),
            ft.Divider(height=15),
            ft.Column(
                expand=True,
                spacing=10,
                controls=[
                    ft.Container(bgcolor=AppColors.TABLE_HEADER_BG, padding=15, border_radius=6, content=ft.Text("Baris Konten 1", color=AppColors.TEXT_PRIMARY)),
                    ft.Container(bgcolor=AppColors.TABLE_HEADER_BG, padding=15, border_radius=6, content=ft.Text("Baris Konten 2", color=AppColors.TEXT_PRIMARY)),
                    ft.Container(bgcolor=AppColors.TABLE_HEADER_BG, padding=15, border_radius=6, content=ft.Text("Baris Konten 3", color=AppColors.TEXT_PRIMARY)),
                ]
            )
        ])
    )

    return right_panel

def layout_body(sidebar: ft.Control, dynamic_content: ft.Control) -> ft.Control:
    # 5. Body Utama (Sidebar Kiri & Konten Tengah)
    body_content = ft.Row(
        expand=True,
        spacing=0,
        controls=[
            # Sidebar Kiri (Ikon Navigasi Vertikal)
            sidebar,
            ft.VerticalDivider(width=1),
            # Area Konten Utama yang dibagi menjadi 2 Kolom (Kiri & Kanan)
            ft.Container(
                expand=True,
                bgcolor=AppColors.PAGE_BG,
                padding=20,
                content=dynamic_content
            )
        ]
    )

    return body_content