# ---- file: modules/app_main/app_main_view.py ----
from __future__ import annotations

from typing import TYPE_CHECKING, Callable, List, Optional

import flet as ft

from core.context import context_manager
from core.theme import AppColors
from modules.app_main.app_main_logic import AppMainLogic
from modules.app_main.app_main_state import AppCategory, ModuleSpec
from modules.app_main.layout import layout_top, layout_header

if TYPE_CHECKING:
    from modules.dashboard.dashboard_state import DashboardAction


class AppMainView(ft.Column):
    def __init__(
        self,
        page: ft.Page,
        logic: AppMainLogic,
        view_provider: Callable[[ModuleSpec], ft.Control],
        categories: List[AppCategory],
        login_view: ft.Control,
        dashboard_provider: Callable[[], ft.Control],
        on_dashboard_action: Optional[Callable[["DashboardAction"], None]] = None,
        on_user_menu_action: Optional[Callable[[str], None]] = None,
        on_location_change: Optional[Callable[[str], None]] = None,
        identity_provider: Optional[Callable[[], tuple[str, str]]] = None,
    ) -> None:
        self.page_ref = page
        self.logic = logic
        self.view_provider = view_provider
        self.categories = categories
        self.login_view = login_view
        self.dashboard_provider = dashboard_provider
        self.on_dashboard_action = on_dashboard_action
        self.identity_provider = identity_provider

        # 1. Kontainer untuk dynamic content modul anak
        self.dynamic_content_container = ft.Container(
            expand=True,
            content=ft.Text("Pilih menu di samping", size=14, color=AppColors.TEXT_MUTED)
        )

        # 2. Sidebar kategori (navigasi tingkat pertama)
        self.category_sidebar = self._build_category_sidebar()

        # 3. Sidebar submenu (daftar modul pada kategori aktif)
        self.submenu_sidebar = ft.Container(
            width=220,
            bgcolor=AppColors.CARD_BG,
            padding=ft.Padding.symmetric(horizontal=8, vertical=10),
            content=self._build_submenu(),
        )
        self.submenu_divider = ft.VerticalDivider(width=1)

        # 4. Area konten utama
        self.read_only_banner = self._build_read_only_banner()
        self.content_area = ft.Container(
            expand=True,
            bgcolor=AppColors.PAGE_BG,
            padding=20,
            content=ft.Column(
                expand=True,
                spacing=12,
                controls=[self.read_only_banner, self.dynamic_content_container],
            ),
        )

        body_content = ft.Row(
            expand=True,
            spacing=0,
            controls=[
                self.category_sidebar,
                ft.VerticalDivider(width=1),
                self.submenu_sidebar,
                self.submenu_divider,
                self.content_area,
            ]
        )

        # 5. Layar login berdiri sendiri: seluruh kerangka aplikasi (top bar,
        #    tab, sidebar, dan submenu) disembunyikan sampai user terautentikasi.
        self.top_bar = layout_top(
            on_user_menu_action=on_user_menu_action,
            on_location_change=on_location_change,
        )
        self.header_bar = layout_header(
            on_dashboard_click=self.logic.show_dashboard_view
        )
        self.body_content = body_content
        self.login_area = ft.Container(
            expand=True,
            bgcolor=AppColors.PAGE_BG,
            content=self.login_view,
        )

        super().__init__(
            expand=True,
            spacing=0,
            controls=[
                self.top_bar,
                self.header_bar,
                self.body_content,
                self.login_area,
            ],
        )

    # ------------------------------------------------------------------
    # Sidebar builders
    # ------------------------------------------------------------------
    def _build_category_sidebar(self) -> ft.Container:
        authenticated = self.logic.state.is_authenticated
        buttons = []
        for index, category in enumerate(self.categories):
            is_active = (
                authenticated and self.logic.state.active_category_index == index
            )
            buttons.append(
                ft.IconButton(
                    icon=category.icon,
                    disabled=not authenticated,
                    disabled_color=AppColors.TEXT_ON_DARK_MUTED,
                    icon_color=AppColors.TEXT_ON_DARK if is_active else AppColors.TEXT_ON_DARK_MUTED,
                    tooltip=category.title,
                    on_click=lambda _, idx=index: self.logic.set_category_index(idx),
                )
            )

        return ft.Container(
            bgcolor=AppColors.DARK_SURFACE,
            width=64,
            padding=ft.Padding.symmetric(vertical=10),
            content=ft.Column(
                horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                spacing=15,
                controls=buttons,
            ),
        )

    def _build_submenu(self) -> ft.Control:
        category = self._get_active_category()
        header = ft.Container(
            padding=ft.Padding.symmetric(horizontal=4, vertical=8),
            content=ft.Text(
                category.title if category else "",
                size=14,
                weight=ft.FontWeight.BOLD,
                color=AppColors.TEXT_PRIMARY,
            ),
        )

        tiles: List[ft.Control] = []
        if category:
            authenticated = self.logic.state.is_authenticated
            module_visible = authenticated and not self.logic.state.show_dashboard
            for index, module in enumerate(category.modules):
                if not self.logic.state.can_view_module(module.id):
                    continue
                is_active = (
                    module_visible and self.logic.state.active_module_index == index
                )
                tiles.append(self._build_module_tile(module, index, is_active))
            if not tiles:
                tiles.append(self._build_no_access_hint())

        return ft.Column(
            spacing=2,
            controls=[header, *tiles],
        )

    def _build_no_access_hint(self) -> ft.Control:
        """Empty state shown when the category holds no permitted module."""
        if not self.logic.state.permissions_resolved():
            message = (
                "Izin pengguna belum tersedia."
                if self.logic.state.is_authenticated
                else "Silakan login terlebih dahulu."
            )
        else:
            message = "Anda tidak memiliki akses ke modul pada kategori ini."
        return ft.Container(
            padding=ft.Padding.symmetric(horizontal=8, vertical=10),
            content=ft.Text(
                message,
                size=11,
                color=AppColors.TEXT_MUTED,
                italic=True,
            ),
        )

    def _build_module_tile(
        self, module: ModuleSpec, index: int, is_active: bool
    ) -> ft.Control:
        locked = not self.logic.state.is_authenticated
        return ft.ListTile(
            leading=ft.Icon(
                module.icon,
                size=20,
                color=(
                    AppColors.TEXT_MUTED
                    if locked
                    else (
                        AppColors.PRIMARY if is_active else AppColors.TEXT_SECONDARY
                    )
                ),
            ),
            title=module.title,
            selected=is_active,
            selected_color=AppColors.PRIMARY,
            selected_tile_color=AppColors.PRIMARY_LIGHT,
            text_color=AppColors.TEXT_MUTED if locked else AppColors.TEXT_PRIMARY,
            disabled=locked,
            on_click=(
                None
                if locked
                else lambda _, idx=index: self.logic.set_module_index(idx)
            ),
        )

    def _build_read_only_banner(self) -> ft.Control:
        """Banner shown while the active context is the read-only group view.

        The logic layer already refuses every write in group mode
        (``AccessScope.require_writable``); this label explains *why* the
        add/edit/delete actions are disabled.
        """
        return ft.Container(
            visible=False,
            bgcolor=AppColors.WARNING_BG,
            padding=ft.Padding.symmetric(horizontal=14, vertical=10),
            border_radius=8,
            content=ft.Row(
                spacing=10,
                controls=[
                    ft.Icon(
                        ft.Icons.VISIBILITY,
                        size=18,
                        color=AppColors.WARNING,
                    ),
                    ft.Text(
                        "Mode grup (konsolidasi): hanya lihat. Pilih perusahaan "
                        "atau cabang pada pemilih konteks untuk menambah atau "
                        "mengubah data.",
                        size=12,
                        color=AppColors.TEXT_SECONDARY,
                        expand=True,
                    ),
                ],
            ),
        )

    def _build_no_access_state(self) -> ft.Control:
        """Content shown when the selected module is no longer permitted."""
        return ft.Container(
            alignment=ft.Alignment.CENTER,
            content=ft.Column(
                tight=True,
                horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                spacing=10,
                controls=[
                    ft.Icon(
                        ft.Icons.LOCK_OUTLINE,
                        size=40,
                        color=AppColors.TEXT_MUTED,
                    ),
                    ft.Text(
                        "Anda tidak memiliki akses ke modul ini.",
                        size=14,
                        color=AppColors.TEXT_SECONDARY,
                    ),
                    ft.Text(
                        "Pilih modul lain atau hubungi administrator.",
                        size=12,
                        color=AppColors.TEXT_MUTED,
                    ),
                ],
            ),
        )

    def _build_loading_state(self) -> ft.Control:        return ft.Container(
            alignment=ft.Alignment.CENTER,
            content=ft.Column(
                tight=True,
                horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                spacing=12,
                controls=[
                    ft.ProgressRing(width=28, height=28, stroke_width=3),
                    ft.Text(
                        "Menyiapkan data...",
                        size=13,
                        color=AppColors.TEXT_MUTED,
                    ),
                ],
            ),
        )

    def _get_active_category(self) -> Optional[AppCategory]:
        if not self.categories:
            return None
        index = self.logic.state.active_category_index
        if 0 <= index < len(self.categories):
            return self.categories[index]
        return None

    # ------------------------------------------------------------------
    # Rendering
    # ------------------------------------------------------------------
    def render(self) -> None:
        authenticated = self.logic.state.is_authenticated

        # Group mode (konsolidasi) is read-only: surface it so the disabled
        # write actions make sense.
        context = context_manager.peek()
        self.read_only_banner.visible = bool(
            authenticated and context is not None and context.is_group_mode()
        )

        # Before login only the login screen is visible; every navigation
        # option (top bar, tabs, sidebars) appears after authentication.
        self.top_bar.visible = authenticated
        self.header_bar.visible = authenticated
        self.body_content.visible = authenticated
        self.login_area.visible = not authenticated

        # Keep the account chip in sync with the signed-in user.
        if self.identity_provider is not None:
            user_name, role_name = self.identity_provider()
            self.top_bar.set_user(user_name, role_name)
        self.top_bar.set_location_options(
            self.logic.state.location_options,
            self.logic.state.active_location_key,
            self.logic.state.location_error_message,
        )

        # Update the active category icon colors. The whole shell is hidden
        # before login, so these controls are only interactive afterwards.
        highlight_category = (
            authenticated and not self.logic.state.show_dashboard
        )
        for index, control in enumerate(self.category_sidebar.content.controls):
            if isinstance(control, ft.IconButton):
                is_active = (
                    highlight_category
                    and self.logic.state.active_category_index == index
                )
                control.disabled = not authenticated
                control.icon_color = (
                    AppColors.TEXT_ON_DARK if is_active else AppColors.TEXT_ON_DARK_MUTED
                )

        # Bangun ulang submenu berdasarkan kategori aktif.
        self.submenu_sidebar.content = self._build_submenu()

        # Tampilkan / sembunyikan submenu sesuai state.
        visible = authenticated and self.logic.state.submenu_visible
        self.submenu_sidebar.visible = visible
        self.submenu_divider.visible = visible

        # Render the dashboard right after login, then the active module view
        # (built and cached on first open). Nothing is loaded before login.
        if not authenticated:
            pass
        elif not self.logic.state.ready:
            self.dynamic_content_container.content = self._build_loading_state()
        elif self.logic.state.show_dashboard:
            self.dynamic_content_container.content = self.dashboard_provider()
        else:
            active_module = self.logic.get_active_module()
            if active_module is not None:
                self.dynamic_content_container.content = self.view_provider(
                    active_module
                )
            elif self.logic.state.permissions_resolved():
                self.dynamic_content_container.content = self._build_no_access_state()
            else:
                self.dynamic_content_container.content = self.dashboard_provider()

        try:
            self.update()
            self.page_ref.update()
        except RuntimeError:
            pass