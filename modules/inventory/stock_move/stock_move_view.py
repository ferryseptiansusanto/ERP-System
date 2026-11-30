# ---- file: modules/inventory/stock_move/stock_move_view.py ----
from __future__ import annotations
from uuid import UUID

from typing import List, Optional

import flet as ft

from core.theme import AppColors
from modules.inventory.stock_move.stock_move_logic import StockMoveLogic
from modules.inventory.stock_move.stock_move_state import (
    StockMoveSnapshot,
    StockMoveState,
)


class StockMoveView(ft.Container):
    def __init__(
        self, page: ft.Page, state: StockMoveState, logic: StockMoveLogic
    ) -> None:
        super().__init__(expand=True, bgcolor=AppColors.PAGE_BG, padding=20)
        self._page = page
        self.state = state
        self.logic = logic

        self.search_field = ft.TextField(
            label="Cari mutasi stok...",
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
            "Belum ada data mutasi stok.",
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
                        ft.Icon(ft.Icons.SWAP_HORIZ, color=AppColors.PRIMARY, size=24),
                        ft.Text("Mutasi Stok", size=20, weight=ft.FontWeight.BOLD),
                    ],
                    spacing=10,
                ),
                ft.Row(
                    controls=[
                        self.search_field,
                        ft.Button(
                            content=ft.Text("Buat Mutasi"),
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
            ft.DataColumn(ft.Text("Tipe")),
            ft.DataColumn(ft.Text("Gudang")),
            ft.DataColumn(ft.Text("Rincian")),
            ft.DataColumn(ft.Text("Referensi")),
            ft.DataColumn(ft.Text("Aksi")),
        ]

    def _update_table(self) -> None:
        if not self.state.moves:
            self.table_container.content.controls = [self.empty_text]
            return
        self.table.rows = [self._build_row(move) for move in self.state.moves]
        self.table_container.content.controls = [self.table]

    def _build_row(self, move: StockMoveSnapshot) -> ft.DataRow:
        warehouse_label = move.warehouse_name
        if move.destination_warehouse_name:
            warehouse_label = (
                f"{move.warehouse_name} → {move.destination_warehouse_name}"
            )
        return ft.DataRow(
            cells=[
                ft.DataCell(ft.Text(move.code)),
                ft.DataCell(self._type_badge(move.move_type)),
                ft.DataCell(ft.Text(warehouse_label)),
                ft.DataCell(ft.Text(move.lines_summary or "-")),
                ft.DataCell(ft.Text(move.reference or "-")),
                ft.DataCell(self._action_buttons(move)),
            ]
        )

    def _type_badge(self, move_type: str) -> ft.Control:
        colors = {
            "IN": AppColors.ACTIVE_BG,
            "OUT": AppColors.DANGER,
            "TRANSFER": AppColors.PRIMARY,
            "ADJUSTMENT": ft.Colors.PURPLE,
        }
        labels = {
            "IN": "Masuk",
            "OUT": "Keluar",
            "TRANSFER": "Transfer",
            "ADJUSTMENT": "Penyesuaian",
        }
        return ft.Container(
            content=ft.Text(
                labels.get(move_type, move_type),
                size=11,
                color=AppColors.TEXT_ON_DARK,
            ),
            bgcolor=colors.get(move_type, AppColors.INACTIVE_BG),
            padding=ft.Padding.symmetric(horizontal=8, vertical=3),
            border_radius=10,
            alignment=ft.Alignment.CENTER,
        )

    def _action_buttons(self, move: StockMoveSnapshot) -> ft.Row:
        return ft.Row(
            spacing=0,
            controls=[
                ft.IconButton(
                    icon=ft.Icons.DELETE,
                    disabled=not self.logic.can("delete"),
                    tooltip="Hapus",
                    icon_color=AppColors.DANGER,
                    icon_size=18,
                    on_click=lambda _, m=move: self._confirm_delete(m),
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
        move_type_dropdown = ft.Dropdown(
            label="Tipe Mutasi",
            value="IN",
            options=[
                ft.dropdown.Option(key="IN", text="Masuk (IN)"),
                ft.dropdown.Option(key="OUT", text="Keluar (OUT)"),
                ft.dropdown.Option(key="TRANSFER", text="Transfer (TRANSFER)"),
                ft.dropdown.Option(key="ADJUSTMENT", text="Penyesuaian (ADJUSTMENT)"),
            ],
            border=ft.OutlineInputBorder(),
        )
        warehouse_dropdown = ft.Dropdown(
            label="Gudang",
            options=self._warehouse_options(),
            border=ft.OutlineInputBorder(),
        )
        destination_dropdown = ft.Dropdown(
            label="Gudang Tujuan (Transfer)",
            options=self._warehouse_options(),
            border=ft.OutlineInputBorder(),
        )
        destination_container = ft.Container(content=destination_dropdown, visible=False)
        product_dropdown = ft.Dropdown(
            label="Produk",
            options=self._product_options(),
            border=ft.OutlineInputBorder(),
        )
        quantity_field = ft.TextField(
            label="Kuantitas", value="1", border=ft.OutlineInputBorder()
        )
        reference_field = ft.TextField(
            label="Referensi", border=ft.OutlineInputBorder()
        )
        note_field = ft.TextField(
            label="Catatan", border=ft.OutlineInputBorder(), multiline=True
        )
        error_text = ft.Text("", color=AppColors.ERROR, size=12)

        def on_type_change(_: ft.ControlEvent) -> None:
            destination_container.visible = (
                move_type_dropdown.value == "TRANSFER"
            )
            dialog.update()

        move_type_dropdown.on_select = on_type_change

        def save(_: ft.ControlEvent) -> None:
            lines = [(self._parse_optional_id(product_dropdown.value), quantity_field.value or "")]
            self.logic.create_move(
                code=code_field.value or "",
                move_type=move_type_dropdown.value or "",
                warehouse_id=self._parse_optional_id(warehouse_dropdown.value),
                destination_warehouse_id=self._parse_optional_id(
                    destination_dropdown.value
                ),
                reference=reference_field.value or "",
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
            title=ft.Text("Buat Mutasi Stok"),
            content=ft.Column(
                tight=True,
                width=420,
                spacing=12,
                controls=[
                    code_field,
                    move_type_dropdown,
                    warehouse_dropdown,
                    destination_container,
                    product_dropdown,
                    quantity_field,
                    reference_field,
                    note_field,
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

    def _confirm_delete(self, move: StockMoveSnapshot) -> None:
        def confirm(_: ft.ControlEvent) -> None:
            self.logic.delete_move(move.id)
            self._close_dialog()

        dialog = ft.AlertDialog(
            modal=True,
            title=ft.Text("Konfirmasi Hapus"),
            content=ft.Text(f"Yakin ingin menghapus mutasi '{move.code}'?"),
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
