# ---- file: modules/inventory/stock_opname/stock_opname_view.py ----
from __future__ import annotations
from uuid import UUID

from datetime import date
from typing import List, Optional

import flet as ft

from core.theme import AppColors
from modules.inventory.stock_opname.stock_opname_logic import StockOpnameLogic
from modules.inventory.stock_opname.stock_opname_state import (
    StockOpnameSnapshot,
    StockOpnameState,
)


class StockOpnameView(ft.Container):
    def __init__(
        self, page: ft.Page, state: StockOpnameState, logic: StockOpnameLogic
    ) -> None:
        super().__init__(expand=True, bgcolor=AppColors.PAGE_BG, padding=20)
        self._page = page
        self.state = state
        self.logic = logic

        self.search_field = ft.TextField(
            label="Cari stock opname...",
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
            "Belum ada data stock opname.",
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
                        ft.Icon(ft.Icons.FACT_CHECK, color=AppColors.PRIMARY, size=24),
                        ft.Text("Stock Opname", size=20, weight=ft.FontWeight.BOLD),
                    ],
                    spacing=10,
                ),
                ft.Row(
                    controls=[
                        self.search_field,
                        ft.Button(
                            content=ft.Text("Buat Opname"),
                            icon=ft.Icons.ADD,
                            bgcolor=AppColors.PRIMARY,
                            disabled=not self.logic.can("create"),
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
            ft.DataColumn(ft.Text("No. Dokumen")),
            ft.DataColumn(ft.Text("Gudang")),
            ft.DataColumn(ft.Text("Tanggal")),
            ft.DataColumn(ft.Text("Status")),
            ft.DataColumn(ft.Text("Rincian")),
            ft.DataColumn(ft.Text("Aksi")),
        ]

    def _update_table(self) -> None:
        if not self.state.opnames:
            self.table_container.content.controls = [self.empty_text]
            return
        self.table.rows = [self._build_row(opname) for opname in self.state.opnames]
        self.table_container.content.controls = [self.table]

    def _build_row(self, opname: StockOpnameSnapshot) -> ft.DataRow:
        return ft.DataRow(
            cells=[
                ft.DataCell(ft.Text(opname.code)),
                ft.DataCell(ft.Text(opname.warehouse_name)),
                ft.DataCell(ft.Text(opname.opname_date)),
                ft.DataCell(self._status_badge(opname.status)),
                ft.DataCell(ft.Text(opname.lines_summary or "-")),
                ft.DataCell(self._action_buttons(opname)),
            ]
        )

    def _status_badge(self, status: str) -> ft.Control:
        is_draft = status == "DRAFT"
        return ft.Container(
            content=ft.Text(
                "Draft" if is_draft else "Selesai",
                size=11,
                color=AppColors.TEXT_ON_DARK,
            ),
            bgcolor=ft.Colors.ORANGE_800 if is_draft else AppColors.ACTIVE_BG,
            padding=ft.Padding.symmetric(horizontal=8, vertical=3),
            border_radius=10,
            alignment=ft.Alignment.CENTER,
        )

    def _action_buttons(self, opname: StockOpnameSnapshot) -> ft.Row:
        buttons: List[ft.Control] = []
        if opname.status == "DRAFT":
            buttons.append(
                ft.IconButton(
                    icon=ft.Icons.CHECK,
                    tooltip="Proses",
                    icon_color=AppColors.ACTIVE_BG,
                    icon_size=18,
                    on_click=lambda _, o=opname: self._confirm_validate(o),
                )
            )
            buttons.append(
                ft.IconButton(
                    icon=ft.Icons.DELETE,
                    disabled=not self.logic.can("delete"),
                    tooltip="Hapus",
                    icon_color=AppColors.DANGER,
                    icon_size=18,
                    on_click=lambda _, o=opname: self._confirm_delete(o),
                )
            )
        return ft.Row(spacing=0, controls=buttons)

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
    def _product_options(self) -> List[ft.dropdown.Option]:
        return [
            ft.dropdown.Option(
                key=str(product.id), text=f"{product.sku} - {product.name}"
            )
            for product in self.state.products
        ]

    def _warehouse_options(self) -> List[ft.dropdown.Option]:
        return [
            ft.dropdown.Option(
                key=str(warehouse.id),
                text=f"{warehouse.code} - {warehouse.name}",
            )
            for warehouse in self.state.warehouses
        ]

    @staticmethod
    def _parse_optional_id(value: Optional[str]) -> Optional[UUID]:
        return UUID(value) if value else None

    # ------------------------------------------------------------------
    # Dialogs
    # ------------------------------------------------------------------
    def _open_create_dialog(self) -> None:
        code_field = ft.TextField(label="No. Dokumen", border=ft.OutlineInputBorder())
        warehouse_dropdown = ft.Dropdown(
            label="Gudang",
            options=self._warehouse_options(),
            border=ft.OutlineInputBorder(),
        )
        date_field = ft.TextField(
            label="Tanggal (YYYY-MM-DD)",
            value=date.today().isoformat(),
            border=ft.OutlineInputBorder(),
        )
        note_field = ft.TextField(
            label="Catatan", border=ft.OutlineInputBorder(), multiline=True
        )
        lines_column = ft.Column(spacing=8)
        line_refs: List[dict] = []
        error_text = ft.Text("", color=AppColors.ERROR, size=12)

        def add_line_row() -> None:
            product_dropdown = ft.Dropdown(
                label="Produk",
                options=self._product_options(),
                expand=True,
                border=ft.OutlineInputBorder(),
            )
            qty_field = ft.TextField(
                label="Kuantitas Aktual",
                value="0",
                width=140,
                border=ft.OutlineInputBorder(),
            )
            row = ft.Row(
                controls=[product_dropdown, qty_field],
                spacing=10,
            )
            line_refs.append(
                {"product": product_dropdown, "qty": qty_field}
            )
            lines_column.controls.append(row)
            dialog.update()

        add_line_row()

        def save(_: ft.ControlEvent) -> None:
            lines = [
                (
                    self._parse_optional_id(ref["product"].value),
                    ref["qty"].value or "",
                )
                for ref in line_refs
            ]
            self.logic.create_opname(
                code=code_field.value or "",
                warehouse_id=self._parse_optional_id(warehouse_dropdown.value),
                opname_date=date_field.value or "",
                note=note_field.value or "",
                lines=lines,
            )
            if self.state.error_message:
                error_text.value = self.state.error_message
                dialog.update()
            else:
                self._close_dialog()

        dialog = ft.AlertDialog(
            modal=True,
            title=ft.Text("Buat Stock Opname"),
            content=ft.Column(
                tight=True,
                width=520,
                spacing=12,
                controls=[
                    code_field,
                    warehouse_dropdown,
                    date_field,
                    note_field,
                    ft.Text("Baris Produk", size=12, weight=ft.FontWeight.BOLD),
                    lines_column,
                    ft.Button(
                        content=ft.Text("Tambah Baris"),
                        icon=ft.Icons.ADD,
                        on_click=lambda _: add_line_row(),
                    ),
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

    def _confirm_validate(self, opname: StockOpnameSnapshot) -> None:
        def confirm(_: ft.ControlEvent) -> None:
            self.logic.validate_opname(opname.id)
            self._close_dialog()

        dialog = ft.AlertDialog(
            modal=True,
            title=ft.Text("Konfirmasi Proses Opname"),
            content=ft.Text(
                f"Proses opname '{opname.code}' akan membuat penyesuaian stok "
                "berdasarkan selisih kuantitas. Lanjutkan?"
            ),
            actions=[
                ft.Button(
                    content=ft.Text("Batal"), on_click=lambda _: self._close_dialog()
                ),
                ft.Button(
                    content=ft.Text("Proses"),
                    bgcolor=AppColors.ACTIVE_BG,
                    color=AppColors.TEXT_ON_DARK,
                    on_click=confirm,
                ),
            ],
        )
        self._page.show_dialog(dialog)

    def _confirm_delete(self, opname: StockOpnameSnapshot) -> None:
        def confirm(_: ft.ControlEvent) -> None:
            self.logic.delete_opname(opname.id)
            self._close_dialog()

        dialog = ft.AlertDialog(
            modal=True,
            title=ft.Text("Konfirmasi Hapus"),
            content=ft.Text(f"Yakin ingin menghapus opname '{opname.code}'?"),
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
