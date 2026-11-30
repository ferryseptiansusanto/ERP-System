# ---- file: modules/master_data/warehouse/warehouse_view.py ----
from __future__ import annotations
from uuid import UUID

from typing import List, Optional

import flet as ft

from core.theme import AppColors
from modules.master_data.warehouse.warehouse_logic import WarehouseLogic
from modules.master_data.warehouse.warehouse_state import (
    WarehouseSnapshot,
    WarehouseState,
)


class WarehouseView(ft.Container):
    def __init__(
        self, page: ft.Page, state: WarehouseState, logic: WarehouseLogic
    ) -> None:
        super().__init__(expand=True, bgcolor=AppColors.PAGE_BG, padding=20)
        self._page = page
        self.state = state
        self.logic = logic

        self.search_field = ft.TextField(
            label="Cari gudang...",
            prefix_icon=ft.Icons.SEARCH,
            border=ft.OutlineInputBorder(),
            width=280,
            on_change=lambda e: self.logic.set_search(e.control.value or ""),
        )

        self.banner = ft.Container(
            visible=False,
            padding=10,
            border_radius=6,
            content=ft.Text("", size=12),
        )

        self.table = ft.DataTable(
            columns=self._build_columns(),
            rows=[],
            heading_row_color=AppColors.TABLE_HEADER_BG,
            heading_text_style=ft.TextStyle(
                color=AppColors.TABLE_HEADER_TEXT,
                weight=ft.FontWeight.BOLD,
                size=12,
            ),
            data_text_style=ft.TextStyle(color=AppColors.TABLE_ROW_TEXT, size=12),
            column_spacing=16,
        )

        self.empty_text = ft.Text(
            "Belum ada data gudang.",
            size=13,
            color=AppColors.TEXT_MUTED,
            italic=True,
        )

        self.table_container = ft.Container(
            expand=True,
            bgcolor=AppColors.CARD_BG,
            border_radius=8,
            border=ft.Border.all(1, AppColors.CARD_BORDER),
            padding=10,
            content=ft.Column(
                expand=True,
                scroll=ft.ScrollMode.AUTO,
                controls=[self.table],
            ),
        )

        header = ft.Row(
            alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
            controls=[
                ft.Row(
                    controls=[
                        ft.Icon(ft.Icons.WAREHOUSE, color=AppColors.PRIMARY, size=24),
                        ft.Text("Gudang", size=20, weight=ft.FontWeight.BOLD),
                    ],
                    spacing=10,
                ),
                ft.Row(
                    controls=[
                        self.search_field,
                        ft.Button(
                            content=ft.Text("Tambah Gudang"),
                            icon=ft.Icons.ADD,
                            bgcolor=AppColors.PRIMARY,
                            color=AppColors.TEXT_ON_DARK,
                            on_click=lambda _: self._open_create_dialog(),
                        ),
                    ],
                    spacing=10,
                ),
            ],
        )

        self.content = ft.Column(
            expand=True,
            spacing=14,
            controls=[
                header,
                self.banner,
                self.table_container,
            ],
        )

        self.render()

    # ------------------------------------------------------------------
    # Rendering
    # ------------------------------------------------------------------
    def render(self) -> None:
        self._update_banner()
        self._update_table()
        try:
            self.update()
        except RuntimeError:
            pass

    def _build_columns(self) -> List[ft.DataColumn]:
        return [
            ft.DataColumn(ft.Text("Kode")),
            ft.DataColumn(ft.Text("Nama")),
            ft.DataColumn(ft.Text("Perusahaan")),
            ft.DataColumn(ft.Text("Status")),
            ft.DataColumn(ft.Text("Aksi")),
        ]

    def _update_table(self) -> None:
        if not self.state.warehouses:
            self.table_container.content.controls = [self.empty_text]
            return
        self.table.rows = [
            self._build_row(warehouse) for warehouse in self.state.warehouses
        ]
        self.table_container.content.controls = [self.table]

    def _build_row(self, warehouse: WarehouseSnapshot) -> ft.DataRow:
        return ft.DataRow(
            cells=[
                ft.DataCell(ft.Text(warehouse.code)),
                ft.DataCell(ft.Text(warehouse.name)),
                ft.DataCell(ft.Text(warehouse.company_name)),
                ft.DataCell(self._status_badge(warehouse.is_active)),
                ft.DataCell(self._action_buttons(warehouse)),
            ]
        )

    def _status_badge(self, is_active: bool) -> ft.Control:
        return ft.Container(
            content=ft.Text(
                "Aktif" if is_active else "Nonaktif",
                size=11,
                color=AppColors.TEXT_ON_DARK,
            ),
            bgcolor=AppColors.ACTIVE_BG if is_active else AppColors.INACTIVE_BG,
            padding=ft.Padding.symmetric(horizontal=8, vertical=3),
            border_radius=10,
            alignment=ft.Alignment.CENTER,
        )

    def _action_buttons(self, warehouse: WarehouseSnapshot) -> ft.Row:
        return ft.Row(
            spacing=0,
            controls=[
                ft.IconButton(
                    icon=ft.Icons.EDIT,
                    tooltip="Ubah",
                    icon_size=18,
                    on_click=lambda _, w=warehouse: self._open_edit_dialog(w),
                ),
                ft.IconButton(
                    icon=ft.Icons.DELETE,
                    tooltip="Hapus",
                    icon_color=AppColors.DANGER,
                    icon_size=18,
                    on_click=lambda _, w=warehouse: self._confirm_delete(w),
                ),
            ],
        )

    def _update_banner(self) -> None:
        if self.state.error_message:
            self.banner.visible = True
            self.banner.bgcolor = AppColors.ERROR_BG
            self.banner.border = ft.Border.all(1, AppColors.ERROR_BORDER)
            self.banner.content.value = self.state.error_message
            self.banner.content.color = AppColors.ERROR
        elif self.state.success_message:
            self.banner.visible = True
            self.banner.bgcolor = AppColors.SUCCESS_BG
            self.banner.border = ft.Border.all(1, AppColors.SUCCESS_BORDER)
            self.banner.content.value = self.state.success_message
            self.banner.content.color = AppColors.SUCCESS
        else:
            self.banner.visible = False

    # ------------------------------------------------------------------
    # Option helpers
    # ------------------------------------------------------------------
    def _company_options(self) -> List[ft.dropdown.Option]:
        options = [ft.dropdown.Option(key="", text="— Pilih Perusahaan —")]
        options.extend(
            ft.dropdown.Option(
                key=str(company.id), text=f"{company.code} - {company.name}"
            )
            for company in self.state.companies
        )
        return options

    @staticmethod
    def _parse_optional_id(value: Optional[str]) -> Optional[UUID]:
        return UUID(value) if value else None

    # ------------------------------------------------------------------
    # Dialogs
    # ------------------------------------------------------------------
    def _open_create_dialog(self) -> None:
        code_field = ft.TextField(label="Kode", border=ft.OutlineInputBorder())
        name_field = ft.TextField(label="Nama", border=ft.OutlineInputBorder())
        company_dropdown = ft.Dropdown(
            label="Perusahaan",
            options=self._company_options(),
            border=ft.OutlineInputBorder(),
        )
        active_switch = ft.Switch(label="Aktif", value=True)
        error_text = ft.Text("", color=AppColors.ERROR, size=12)

        def save(_: ft.ControlEvent) -> None:
            self.logic.create_warehouse(
                code=code_field.value or "",
                name=name_field.value or "",
                company_id=self._parse_optional_id(company_dropdown.value),
                is_active=active_switch.value,
            )
            if self.state.error_message:
                error_text.value = self.state.error_message
                dialog.update()
            else:
                self._close_dialog()

        dialog = ft.AlertDialog(
            modal=True,
            title=ft.Text("Tambah Gudang"),
            content=ft.Column(
                tight=True,
                width=360,
                spacing=12,
                controls=[
                    code_field,
                    name_field,
                    company_dropdown,
                    active_switch,
                    error_text,
                ],
            ),
            actions=[
                ft.Button(
                    content=ft.Text("Batal"), on_click=lambda _: self._close_dialog()
                ),
                ft.Button(
                    content=ft.Text("Simpan"),
                    bgcolor=AppColors.PRIMARY,
                    color=AppColors.TEXT_ON_DARK,
                    on_click=save,
                ),
            ],
        )
        self._page.show_dialog(dialog)

    def _open_edit_dialog(self, warehouse: WarehouseSnapshot) -> None:
        name_field = ft.TextField(
            label="Nama", value=warehouse.name, border=ft.OutlineInputBorder()
        )
        company_dropdown = ft.Dropdown(
            label="Perusahaan",
            options=self._company_options(),
            value=str(warehouse.company_id),
            border=ft.OutlineInputBorder(),
        )
        active_switch = ft.Switch(label="Aktif", value=warehouse.is_active)
        error_text = ft.Text("", color=AppColors.ERROR, size=12)

        def save(_: ft.ControlEvent) -> None:
            self.logic.update_warehouse(
                warehouse_id=warehouse.id,
                name=name_field.value or "",
                company_id=self._parse_optional_id(company_dropdown.value),
                is_active=active_switch.value,
            )
            if self.state.error_message:
                error_text.value = self.state.error_message
                dialog.update()
            else:
                self._close_dialog()

        dialog = ft.AlertDialog(
            modal=True,
            title=ft.Text(f"Ubah Gudang: {warehouse.code}"),
            content=ft.Column(
                tight=True,
                width=360,
                spacing=12,
                controls=[
                    ft.Text(f"Kode: {warehouse.code}", size=12, color=AppColors.TEXT_MUTED),
                    name_field,
                    company_dropdown,
                    active_switch,
                    error_text,
                ],
            ),
            actions=[
                ft.Button(
                    content=ft.Text("Batal"), on_click=lambda _: self._close_dialog()
                ),
                ft.Button(
                    content=ft.Text("Simpan"),
                    bgcolor=AppColors.PRIMARY,
                    color=AppColors.TEXT_ON_DARK,
                    on_click=save,
                ),
            ],
        )
        self._page.show_dialog(dialog)

    def _confirm_delete(self, warehouse: WarehouseSnapshot) -> None:
        def confirm(_: ft.ControlEvent) -> None:
            self.logic.delete_warehouse(warehouse.id)
            self._close_dialog()

        dialog = ft.AlertDialog(
            modal=True,
            title=ft.Text("Konfirmasi Hapus"),
            content=ft.Text(f"Yakin ingin menghapus gudang '{warehouse.name}'?"),
            actions=[
                ft.Button(
                    content=ft.Text("Batal"), on_click=lambda _: self._close_dialog()
                ),
                ft.Button(
                    content=ft.Text("Hapus"),
                    bgcolor=AppColors.DANGER,
                    color=AppColors.TEXT_ON_DARK,
                    on_click=confirm,
                ),
            ],
        )
        self._page.show_dialog(dialog)

    def _close_dialog(self) -> None:
        self._page.pop_dialog()
