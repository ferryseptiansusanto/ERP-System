# ---- file: modules/inventory/stock_card/stock_card_view.py ----
from __future__ import annotations
from uuid import UUID

from decimal import Decimal
from typing import List, Optional

import flet as ft

from core.theme import AppColors
from modules.inventory.stock_card.stock_card_logic import StockCardLogic
from modules.inventory.stock_card.stock_card_state import (
    StockCardRow,
    StockCardState,
)


class StockCardView(ft.Container):
    def __init__(
        self, page: ft.Page, state: StockCardState, logic: StockCardLogic
    ) -> None:
        super().__init__(expand=True, bgcolor=AppColors.PAGE_BG, padding=20)
        self._page = page
        self.state = state
        self.logic = logic

        self.product_dropdown = ft.Dropdown(
            label="Produk",
            options=[],
            border=ft.OutlineInputBorder(),
            width=280,
            on_select=lambda e: self.logic.set_product(
                self._parse_optional_id(e.control.value)
            ),
        )

        self.warehouse_dropdown = ft.Dropdown(
            label="Gudang",
            options=[],
            border=ft.OutlineInputBorder(),
            width=220,
            on_select=lambda e: self.logic.set_warehouse(
                self._parse_optional_id(e.control.value)
            ),
        )

        self.on_hand_text = ft.Text(
            "0", size=24, weight=ft.FontWeight.BOLD, color=AppColors.PRIMARY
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
            "Pilih produk untuk melihat kartu stok.",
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

        summary_card = ft.Container(
            bgcolor=AppColors.CARD_BG,
            border_radius=8,
            border=ft.Border.all(1, AppColors.CARD_BORDER),
            padding=16,
            content=ft.Row(
                alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                controls=[
                    ft.Text("Stok Tersedia", size=14, color=AppColors.TEXT_SECONDARY),
                    self.on_hand_text,
                ],
            ),
        )

        header = ft.Row(
            alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
            controls=[
                ft.Row(
                    controls=[
                        ft.Icon(ft.Icons.RECEIPT_LONG, color=AppColors.PRIMARY, size=24),
                        ft.Text("Kartu Stok", size=20, weight=ft.FontWeight.BOLD),
                    ],
                    spacing=10,
                ),
                ft.Row(
                    controls=[self.product_dropdown, self.warehouse_dropdown],
                    spacing=10,
                ),
            ],
        )

        self.content = ft.Column(
            expand=True,
            spacing=14,
            controls=[
                header,
                summary_card,
                self.banner,
                self.table_container,
            ],
        )

        self.render()

    # ------------------------------------------------------------------
    # Rendering
    # ------------------------------------------------------------------
    def render(self) -> None:
        self.product_dropdown.options = self._product_options()
        self.warehouse_dropdown.options = self._warehouse_options()
        self._sync_selection()
        self.on_hand_text.value = self._format_qty(self.state.on_hand)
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
            ft.DataColumn(ft.Text("Referensi")),
            ft.DataColumn(ft.Text("Kuantitas")),
            ft.DataColumn(ft.Text("Saldo")),
        ]

    def _update_table(self) -> None:
        if not self.state.card_rows:
            self.table_container.content.controls = [self.empty_text]
            return
        self.table.rows = [self._build_row(row) for row in self.state.card_rows]
        self.table_container.content.controls = [self.table]

    def _build_row(self, row: StockCardRow) -> ft.DataRow:
        warehouse_label = row.warehouse_name
        if row.destination_warehouse_name:
            warehouse_label = f"{row.warehouse_name} → {row.destination_warehouse_name}"
        return ft.DataRow(
            cells=[
                ft.DataCell(ft.Text(row.code)),
                ft.DataCell(self._type_badge(row.move_type)),
                ft.DataCell(ft.Text(warehouse_label)),
                ft.DataCell(ft.Text(row.reference or "-")),
                ft.DataCell(ft.Text(self._format_qty(row.quantity))),
                ft.DataCell(ft.Text(self._format_qty(row.balance))),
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

    def _update_banner(self) -> None:
        self.banner.visible = bool(self.state.error_message)
        if self.state.error_message:
            self.banner.bgcolor = AppColors.ERROR_BG
            self.banner.border = ft.Border.all(1, AppColors.ERROR_BORDER)
            self.banner.content.value = self.state.error_message
            self.banner.content.color = AppColors.ERROR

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
        options = [ft.dropdown.Option(key="", text="Semua Gudang")]
        options.extend(
            ft.dropdown.Option(
                key=str(warehouse.id),
                text=f"{warehouse.code} - {warehouse.name}",
            )
            for warehouse in self.state.warehouses
        )
        return options

    def _sync_selection(self) -> None:
        self.product_dropdown.value = (
            str(self.state.selected_product_id)
            if self.state.selected_product_id is not None
            else None
        )
        self.warehouse_dropdown.value = (
            str(self.state.selected_warehouse_id)
            if self.state.selected_warehouse_id is not None
            else ""
        )

    @staticmethod
    def _parse_optional_id(value: Optional[str]) -> Optional[UUID]:
        return UUID(value) if value else None

    @staticmethod
    def _format_qty(value: Decimal) -> str:
        return f"{value:,.4f}".rstrip("0").rstrip(".") if value else "0"
