# ---- file: modules/accounting/financial_report/financial_report_view.py ----
from __future__ import annotations

from decimal import Decimal
from typing import List

import flet as ft

from core.theme import AppColors
from modules.accounting.financial_report.financial_report_logic import (
    FinancialReportLogic,
)
from modules.accounting.financial_report.financial_report_state import (
    AccountBalanceRow,
    FinancialReportState,
)


class FinancialReportView(ft.Container):
    def __init__(
        self, page: ft.Page, state: FinancialReportState, logic: FinancialReportLogic
    ) -> None:
        super().__init__(expand=True, bgcolor=AppColors.PAGE_BG, padding=20)
        self._page = page
        self.state = state
        self.logic = logic

        self.as_of_field = ft.TextField(
            label="Sampai Tanggal (YYYY-MM-DD)",
            border=ft.OutlineInputBorder(),
            width=260,
            on_change=lambda e: self.logic.set_as_of_date(e.control.value or ""),
        )

        self.banner = ft.Container(
            visible=False,
            padding=10,
            border_radius=6,
            content=ft.Text("", size=12),
        )

        self.balance_sheet = ft.Column(scroll=ft.ScrollMode.AUTO)
        self.income_statement = ft.Column(scroll=ft.ScrollMode.AUTO)

        header = ft.Row(
            alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
            controls=[
                ft.Row(
                    controls=[
                        ft.Icon(ft.Icons.BAR_CHART, color=AppColors.PRIMARY, size=24),
                        ft.Text(
                            "Laporan Keuangan", size=20, weight=ft.FontWeight.BOLD
                        ),
                    ],
                    spacing=10,
                ),
                self.as_of_field,
            ],
        )

        self.content = ft.Column(
            expand=True,
            spacing=14,
            controls=[
                header,
                self.banner,
                ft.Row(
                    expand=True,
                    spacing=14,
                    controls=[
                        self._panel("Neraca", self.balance_sheet),
                        self._panel("Laba Rugi", self.income_statement),
                    ],
                ),
            ],
        )

        self.render()

    # ------------------------------------------------------------------
    # Rendering
    # ------------------------------------------------------------------
    def render(self) -> None:
        self._update_banner()
        self.balance_sheet.controls = self._build_balance_sheet()
        self.income_statement.controls = self._build_income_statement()
        try:
            self.update()
        except RuntimeError:
            pass

    def _panel(self, title: str, child: ft.Column) -> ft.Container:
        return ft.Container(
            expand=1,
            bgcolor=AppColors.CARD_BG,
            border_radius=8,
            border=ft.Border.all(1, AppColors.CARD_BORDER),
            padding=14,
            content=ft.Column(
                expand=True,
                spacing=10,
                controls=[
                    ft.Text(title, size=16, weight=ft.FontWeight.BOLD),
                    child,
                ],
            ),
        )

    # ------------------------------------------------------------------
    # Balance sheet
    # ------------------------------------------------------------------
    def _build_balance_sheet(self) -> List[ft.Control]:
        controls: List[ft.Control] = [
            self._section_title("ASET"),
        ]
        controls.extend(self._rows(self.state.asset_rows))
        controls.append(self._total_row("Total Aset", self.state.total_assets))

        controls.append(self._section_title("KEWAJIBAN"))
        controls.extend(self._rows(self.state.liability_rows))
        controls.append(
            self._total_row("Total Kewajiban", self.state.total_liabilities)
        )

        controls.append(self._section_title("MODAL"))
        controls.extend(self._rows(self.state.equity_rows))
        controls.append(self._total_row("Total Modal", self.state.total_equity))

        total_liab_equity = self.state.total_liabilities + self.state.total_equity
        controls.append(
            self._total_row("Total Kewajiban + Modal", total_liab_equity)
        )
        return controls

    def _build_income_statement(self) -> List[ft.Control]:
        controls: List[ft.Control] = [
            self._section_title("PENDAPATAN"),
        ]
        controls.extend(self._rows(self.state.revenue_rows))
        controls.append(self._total_row("Total Pendapatan", self.state.total_revenue))

        controls.append(self._section_title("BEBAN"))
        controls.extend(self._rows(self.state.expense_rows))
        controls.append(self._total_row("Total Beban", self.state.total_expense))

        controls.append(
            self._total_row("Laba Bersih", self.state.net_income, highlight=True)
        )
        return controls

    def _rows(self, rows: List[AccountBalanceRow]) -> List[ft.Control]:
        return [
            ft.Row(
                alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                controls=[
                    ft.Text(
                        f"{row.code} - {row.name}",
                        size=12,
                        color=AppColors.TEXT_SECONDARY,
                        expand=True,
                    ),
                    ft.Text(
                        self._format_decimal(row.balance),
                        size=12,
                        color=AppColors.TEXT_PRIMARY,
                    ),
                ],
            )
            for row in rows
        ]

    def _section_title(self, title: str) -> ft.Control:
        return ft.Text(
            title,
            size=12,
            weight=ft.FontWeight.BOLD,
            color=AppColors.PRIMARY,
        )

    def _total_row(
        self, label: str, value: Decimal, highlight: bool = False
    ) -> ft.Control:
        return ft.Row(
            alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
            controls=[
                ft.Text(
                    label,
                    size=13,
                    weight=ft.FontWeight.BOLD,
                    color=AppColors.TEXT_PRIMARY,
                    expand=True,
                ),
                ft.Text(
                    self._format_decimal(value),
                    size=13,
                    weight=ft.FontWeight.BOLD,
                    color=AppColors.SUCCESS if highlight else AppColors.TEXT_PRIMARY,
                ),
            ],
        )

    def _update_banner(self) -> None:
        self.banner.visible = bool(self.state.error_message)
        if self.state.error_message:
            self.banner.bgcolor = AppColors.ERROR_BG
            self.banner.border = ft.Border.all(1, AppColors.ERROR_BORDER)
            self.banner.content.value = self.state.error_message
            self.banner.content.color = AppColors.ERROR

    @staticmethod
    def _format_decimal(value: Decimal) -> str:
        return f"{value:,.2f}"
