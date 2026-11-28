# ---- file: modules/app_main/app_main_view.py ----
import flet as ft
from core.theme import AppColors
from typing import Callable, List, Optional
from modules.app_main.app_main_logic import AppMainLogic
from modules.app_main.app_main_state import AppCategory, ModuleSpec
from modules.app_main.layout import layout_top, layout_header

class AppMainView(ft.Column):
    def __init__(
        self,
        page: ft.Page,
        logic: AppMainLogic,
        view_provider: Callable[[ModuleSpec], ft.Control],
        categories: List[AppCategory],
    ) -> None:
        self.page_ref = page
        self.logic = logic
        self.view_provider = view_provider
        self.categories = categories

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
        self.content_area = ft.Container(
            expand=True,
            bgcolor=AppColors.PAGE_BG,
            padding=20,
            content=self.dynamic_content_container,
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

        super().__init__(
            expand=True,
            spacing=0,
            controls=[
                layout_top(),
                layout_header(),
                body_content,
            ],
        )

    # ------------------------------------------------------------------
    # Sidebar builders
    # ------------------------------------------------------------------
    def _build_category_sidebar(self) -> ft.Container:
        buttons = []
        for index, category in enumerate(self.categories):
            is_active = self.logic.state.active_category_index == index
            buttons.append(
                ft.IconButton(
                    icon=category.icon,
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
            for index, module in enumerate(category.modules):
                is_active = self.logic.state.active_module_index == index
                tiles.append(self._build_module_tile(module, index, is_active))

        return ft.Column(
            spacing=2,
            controls=[header, *tiles],
        )

    def _build_module_tile(
        self, module: ModuleSpec, index: int, is_active: bool
    ) -> ft.Control:
        return ft.ListTile(
            leading=ft.Icon(
                module.icon,
                size=20,
                color=AppColors.PRIMARY if is_active else AppColors.TEXT_SECONDARY,
            ),
            title=module.title,
            selected=is_active,
            selected_color=AppColors.PRIMARY,
            selected_tile_color=AppColors.PRIMARY_LIGHT,
            text_color=AppColors.TEXT_PRIMARY,
            on_click=lambda _, idx=index: self.logic.set_module_index(idx),
        )

    def _build_loading_state(self) -> ft.Control:
        return ft.Container(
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
        # Update warna ikon kategori yang aktif.
        for index, control in enumerate(self.category_sidebar.content.controls):
            if isinstance(control, ft.IconButton):
                is_active = self.logic.state.active_category_index == index
                control.icon_color = (
                    AppColors.TEXT_ON_DARK if is_active else AppColors.TEXT_ON_DARK_MUTED
                )

        # Bangun ulang submenu berdasarkan kategori aktif.
        self.submenu_sidebar.content = self._build_submenu()

        # Tampilkan / sembunyikan submenu sesuai state.
        visible = self.logic.state.submenu_visible
        self.submenu_sidebar.visible = visible
        self.submenu_divider.visible = visible

        # Tampilkan view dari modul aktif (dibuat & di-cache saat pertama dibuka).
        if not self.logic.state.ready:
            self.dynamic_content_container.content = self._build_loading_state()
        else:
            active_module = self.logic.get_active_module()
            if active_module is not None:
                self.dynamic_content_container.content = self.view_provider(
                    active_module
                )
            else:
                self.dynamic_content_container.content = ft.Text(
                    "Pilih menu di samping", size=14, color=AppColors.TEXT_MUTED
                )

        try:
            self.update()
            self.page_ref.update()
        except RuntimeError:
            pass