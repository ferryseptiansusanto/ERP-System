# ---- file: modules/purchasing/vendor_bill/vendor_bill_view.py ----
from __future__ import annotations
from uuid import UUID

from datetime import date
from decimal import Decimal
from typing import List, Optional

import flet as ft

from core.theme import AppColors
from modules.purchasing.vendor_bill.vendor_bill_logic import VendorBillLogic
from modules.purchasing.vendor_bill.vendor_bill_state import (
    VendorBillSnapshot,
    VendorBillState,
)


class VendorBillView(ft.Container):
    def __init__(
        self, page: ft.Page, state: VendorBillState, logic: VendorBillLogic
    ) -> None:
        super().__init__(expand=True, bgcolor=AppColors.PAGE_BG, padding=20)
        self._page = page
        self.state = state
        self.logic = logic

        self.search_field = ft.TextField(
            label="Cari vendor bill...",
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
            "Belum ada data vendor bill.",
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
                        ft.Icon(ft.Icons.PAYMENTS, color=AppColors.PRIMARY, size=24),
                        ft.Text("Vendor Bill", size=20, weight=ft.FontWeight.BOLD),
                    ],
                    spacing=10,
                ),
                ft.Row(
                    controls=[
                        self.search_field,
                        ft.Button(
                            content=ft.Text("Buat Tagihan"),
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
            ft.DataColumn(ft.Text("Tanggal")),
            ft.DataColumn(ft.Text("Jatuh Tempo")),
            ft.DataColumn(ft.Text("Vendor")),
            ft.DataColumn(ft.Text("Total")),
            ft.DataColumn(ft.Text("Mata Uang")),
            ft.DataColumn(ft.Text("Nilai Dasar")),
            ft.DataColumn(ft.Text("Status")),
            ft.DataColumn(ft.Text("Aksi")),
        ]

    def _update_table(self) -> None:
        if not self.state.bills:
            self.table_container.content.controls = [self.empty_text]
            return
        self.table.rows = [self._build_row(bill) for bill in self.state.bills]
        self.table_container.content.controls = [self.table]

    def _build_row(self, bill: VendorBillSnapshot) -> ft.DataRow:
        return ft.DataRow(
            cells=[
                ft.DataCell(ft.Text(bill.code)),
                ft.DataCell(ft.Text(bill.bill_date)),
                ft.DataCell(ft.Text(bill.due_date or "-")),
                ft.DataCell(ft.Text(bill.vendor_name)),
                ft.DataCell(ft.Text(self._format_decimal(bill.total_amount))),
                ft.DataCell(ft.Text(bill.currency)),
                ft.DataCell(ft.Text(self._format_decimal(bill.amount_in_base_ccy))),
                ft.DataCell(self._status_badge(bill.status)),
                ft.DataCell(self._action_buttons(bill)),
            ]
        )

    def _status_badge(self, status: str) -> ft.Control:
        is_draft = status == "DRAFT"
        return ft.Container(
            content=ft.Text(
                "Draft" if is_draft else status,
                size=11,
                color=AppColors.TEXT_ON_DARK,
            ),
            bgcolor=ft.Colors.ORANGE_800 if is_draft else AppColors.ACTIVE_BG,
            padding=ft.Padding.symmetric(horizontal=8, vertical=3),
            border_radius=10,
            alignment=ft.Alignment.CENTER,
        )

    def _action_buttons(self, bill: VendorBillSnapshot) -> ft.Row:
        return ft.Row(
            spacing=0,
            controls=[
                ft.IconButton(
                    icon=ft.Icons.DELETE,
                    disabled=not self.logic.can("delete"),
                    tooltip="Hapus",
                    icon_color=AppColors.DANGER,
                    icon_size=18,
                    on_click=lambda _, b=bill: self._confirm_delete(b),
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

    @staticmethod
    def _format_decimal(value: Decimal) -> str:
        return f"{value:,.2f}"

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

    def _vendor_options(self) -> List[ft.dropdown.Option]:
        return [
            ft.dropdown.Option(
                key=str(vendor.id), text=f"{vendor.code} - {vendor.name}"
            )
            for vendor in self.state.vendors
        ]

    @staticmethod
    def _parse_optional_id(value: Optional[str]) -> Optional[UUID]:
        return UUID(value) if value else None

    # ------------------------------------------------------------------
    # Dialogs
    # ------------------------------------------------------------------
    def _open_create_dialog(self) -> None:
        code_field = ft.TextField(label="No. Dokumen", border=ft.OutlineInputBorder())
        date_field = ft.TextField(
            label="Tanggal (YYYY-MM-DD)",
            value=date.today().isoformat(),
            border=ft.OutlineInputBorder(),
        )
        due_date_field = ft.TextField(
            label="Jatuh Tempo (YYYY-MM-DD)",
            border=ft.OutlineInputBorder(),
        )
        vendor_dropdown = ft.Dropdown(
            label="Vendor",
            options=self._vendor_options(),
            border=ft.OutlineInputBorder(),
        )
        note_field = ft.TextField(
            label="Catatan", border=ft.OutlineInputBorder(), multiline=True
        )
        product_dropdown = ft.Dropdown(
            label="Produk",
            options=self._product_options(),
            border=ft.OutlineInputBorder(),
        )
        description_field = ft.TextField(
            label="Deskripsi Baris", border=ft.OutlineInputBorder()
        )
        quantity_field = ft.TextField(
            label="Kuantitas", value="1", border=ft.OutlineInputBorder()
        )
        price_field = ft.TextField(
            label="Harga Satuan", value="0", border=ft.OutlineInputBorder()
        )
        currency_field = ft.TextField(
            label="Mata uang",
            value=self.state.functional_currency or "IDR",
            border=ft.OutlineInputBorder(),
        )
        error_text = ft.Text("", color=AppColors.ERROR, size=12)

        def save(_: ft.ControlEvent) -> None:
            lines = [
                (
                    self._parse_optional_id(product_dropdown.value),
                    description_field.value or "",
                    quantity_field.value or "",
                    price_field.value or "",
                )
            ]
            self.logic.create_bill(
                code=code_field.value or "",
                bill_date=date_field.value or "",
                due_date=due_date_field.value or "",
                vendor_id=self._parse_optional_id(vendor_dropdown.value),
                note=note_field.value or "",
                lines=lines,
                currency=currency_field.value or "",
            )
            if self.state.error_message:
                error_text.value = self.state.error_message
                dialog.update()
            else:
                self._close_dialog()

        dialog = ft.AlertDialog(
            modal=True,
            title=ft.Text("Buat Vendor Bill"),
            content=ft.Column(
                tight=True,
                width=420,
                spacing=12,
                controls=[
                    code_field,
                    date_field,
                    due_date_field,
                    vendor_dropdown,
                    note_field,
                    product_dropdown,
                    description_field,
                    quantity_field,
                    price_field,
                    currency_field,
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

    def _confirm_delete(self, bill: VendorBillSnapshot) -> None:
        def confirm(_: ft.ControlEvent) -> None:
            self.logic.delete_bill(bill.id)
            self._close_dialog()

        dialog = ft.AlertDialog(
            modal=True,
            title=ft.Text("Konfirmasi Hapus"),
            content=ft.Text(f"Yakin ingin menghapus '{bill.code}'?"),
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
