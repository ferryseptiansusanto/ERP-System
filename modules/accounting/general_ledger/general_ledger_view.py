# ---- file: modules/accounting/general_ledger/general_ledger_view.py ----
from __future__ import annotations
from uuid import UUID

from decimal import Decimal
from typing import List, Optional

import flet as ft

from core.theme import AppColors
from modules.accounting.general_ledger.general_ledger_logic import GeneralLedgerLogic
from modules.accounting.general_ledger.general_ledger_state import (
    GeneralLedgerState,
    LedgerRow,
)


class GeneralLedgerView(ft.Container):
    def __init__(
        self, page: ft.Page, state: GeneralLedgerState, logic: GeneralLedgerLogic
    ) -> None:
        super().__init__(expand=True, bgcolor=AppColors.PAGE_BG, padding=20)
        self._page = page
        self.state = state
        self.logic = logic

        self.account_dropdown = ft.Dropdown(
            label="Akun",
            options=[],
            border=ft.OutlineInputBorder(),
            width=320,
            on_select=lambda e: self.logic.set_account(
                self._parse_optional_id(e.control.value)
            ),
        )

        self.as_of_field = ft.TextField(
            label="Sampai Tanggal (YYYY-MM-DD)",
            border=ft.OutlineInputBorder(),
            width=260,
            on_change=lambda e: self.logic.set_as_of_date(e.control.value or ""),
        )

        self.balance_text = ft.Text(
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
            "Pilih akun untuk melihat buku besar.",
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
                    ft.Text("Saldo Akun", size=14, color=AppColors.TEXT_SECONDARY),
                    self.balance_text,
                ],
            ),
        )

        header = ft.Row(
            alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
            controls=[
                ft.Row(
                    controls=[
                        ft.Icon(
                            ft.Icons.ACCOUNT_BALANCE_WALLET,
                            color=AppColors.PRIMARY,
                            size=24,
                        ),
                        ft.Text("Buku Besar", size=20, weight=ft.FontWeight.BOLD),
                    ],
                    spacing=10,
                ),
                ft.Row(
                    controls=[self.account_dropdown, self.as_of_field],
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
        self.account_dropdown.options = self._account_options()
        self._sync_selection()
        self.balance_text.value = self._format_decimal(self.state.balance)
        self._update_banner()
        self._update_table()
        try:
            self.update()
        except RuntimeError:
            pass

    def _build_columns(self) -> List[ft.DataColumn]:
        return [
            ft.DataColumn(ft.Text("No. Jurnal")),
            ft.DataColumn(ft.Text("Tanggal")),
            ft.DataColumn(ft.Text("Debit")),
            ft.DataColumn(ft.Text("Kredit")),
            ft.DataColumn(ft.Text("Saldo")),
        ]

    def _update_table(self) -> None:
        if not self.state.ledger_rows:
            self.table_container.content.controls = [self.empty_text]
            return
        self.table.rows = [self._build_row(row) for row in self.state.ledger_rows]
        self.table_container.content.controls = [self.table]

    def _build_row(self, row: LedgerRow) -> ft.DataRow:
        return ft.DataRow(
            cells=[
                ft.DataCell(ft.Text(row.entry_code)),
                ft.DataCell(ft.Text(row.entry_date)),
                ft.DataCell(ft.Text(self._format_decimal(row.debit))),
                ft.DataCell(ft.Text(self._format_decimal(row.credit))),
                ft.DataCell(ft.Text(self._format_decimal(row.balance))),
            ]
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
    def _account_options(self) -> List[ft.dropdown.Option]:
        return [
            ft.dropdown.Option(
                key=str(account.id), text=f"{account.code} - {account.name}"
            )
            for account in self.state.accounts
        ]

    def _sync_selection(self) -> None:
        self.account_dropdown.value = (
            str(self.state.selected_account_id)
            if self.state.selected_account_id is not None
            else None
        )

    @staticmethod
    def _parse_optional_id(value: Optional[str]) -> Optional[UUID]:
        return UUID(value) if value else None

    @staticmethod
    def _format_decimal(value: Decimal) -> str:
        return f"{value:,.2f}"
