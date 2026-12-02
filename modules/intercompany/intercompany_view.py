"""Flet view for the intercompany reconciliation module.

The view only renders :class:`~modules.intercompany.intercompany_state.IntercompanyState`
and forwards user intent to :class:`~modules.intercompany.intercompany_logic.IntercompanyLogic`
— no queries, no business rules (``10-architecture.md``). Layout: the header
selects the group and cut-off date, the first card shows the reconciliation of
every entity pair, and the second card lists the transactions with their
elimination status.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import List, Optional
from uuid import UUID

import flet as ft

from core.theme import AppColors
from modules.intercompany.intercompany_logic import IntercompanyLogic
from modules.intercompany.intercompany_state import (
    IntercompanyState,
    ReconciliationSnapshot,
    TransactionSnapshot,
)


class IntercompanyView(ft.Container):
    def __init__(
        self, page: ft.Page, state: IntercompanyState, logic: IntercompanyLogic
    ) -> None:
        super().__init__(expand=True, bgcolor=AppColors.PAGE_BG, padding=20)
        self._page = page
        self.state = state
        self.logic = logic

        self.progress = ft.ProgressRing(
            width=16, height=16, stroke_width=2, visible=False
        )
        self.group_dropdown = ft.Dropdown(
            label="Grup konsolidasi",
            width=300,
            options=[],
            border=ft.OutlineInputBorder(),
            on_select=self._on_group_select,
        )
        self.as_of_field = ft.TextField(
            label="Per tanggal (YYYY-MM-DD)",
            width=190,
            border=ft.OutlineInputBorder(),
            on_submit=lambda _: self._apply_as_of(),
        )
        self.apply_button = ft.IconButton(
            icon=ft.Icons.FILTER_ALT,
            tooltip="Terapkan tanggal",
            on_click=lambda _: self._apply_as_of(),
        )
        self.refresh_button = ft.IconButton(
            icon=ft.Icons.REFRESH,
            tooltip="Muat ulang",
            on_click=lambda _: self.logic.refresh(),
        )
        self.new_button = ft.Button(
            content=ft.Text("Transaksi Baru"),
            icon=ft.Icons.ADD,
            bgcolor=AppColors.PRIMARY,
            color=AppColors.TEXT_ON_DARK,
            on_click=lambda _: self._open_transaction_dialog(),
        )
        self.reconcile_button = ft.Button(
            content=ft.Text("Rekonsiliasi"),
            icon=ft.Icons.CALCULATE,
            on_click=lambda _: self.logic.reconcile(),
        )
        self.eliminate_button = ft.Button(
            content=ft.Text("Eliminasi Otomatis"),
            icon=ft.Icons.LAYERS_CLEAR,
            bgcolor=AppColors.SUCCESS_ACTION,
            color=AppColors.TEXT_ON_DARK,
            on_click=lambda _: self._confirm_eliminate(),
        )

        self.banner = ft.Container(
            visible=False,
            padding=10,
            border_radius=6,
            content=ft.Text("", size=12),
        )

        self.status_value = ft.Text(
            "-", size=16, weight=ft.FontWeight.BOLD, color=AppColors.TEXT_PRIMARY
        )
        self.difference_value = ft.Text("-", size=16, weight=ft.FontWeight.BOLD)
        self.open_value = ft.Text(
            "0", size=16, weight=ft.FontWeight.BOLD, color=AppColors.TEXT_PRIMARY
        )
        self.currency_value = ft.Text(
            "-", size=16, weight=ft.FontWeight.BOLD, color=AppColors.TEXT_PRIMARY
        )

        self.reconciliation_table = self._table(
            ["Pasangan Entitas", "Keluar", "Masuk", "Selisih", "Status", "Transaksi"]
        )
        self.reconciliation_empty = ft.Text(
            "Pilih grup untuk melihat rekonsiliasi antar entitas.",
            size=13,
            color=AppColors.TEXT_MUTED,
            italic=True,
        )
        self.reconciliation_container = self._scroll_card(
            [self.reconciliation_empty]
        )

        self.transactions_table = self._table(
            [
                "Tanggal",
                "Jenis",
                "No. Dokumen",
                "Dari",
                "Ke",
                "Nilai",
                "Mata Uang",
                "Nilai Grup",
                "Status",
                "Aksi",
            ]
        )
        self.transactions_empty = ft.Text(
            "Belum ada transaksi intercompany pada grup ini.",
            size=13,
            color=AppColors.TEXT_MUTED,
            italic=True,
        )
        self.transactions_container = self._scroll_card([self.transactions_empty])

        self.content = ft.Column(
            expand=True,
            spacing=14,
            controls=[
                self._build_header(),
                self.banner,
                self._build_summary(),
                ft.Column(
                    expand=2,
                    spacing=8,
                    controls=[
                        self._section_title("Rekonsiliasi per pasangan entitas"),
                        self.reconciliation_container,
                    ],
                ),
                ft.Column(
                    expand=3,
                    spacing=8,
                    controls=[
                        self._section_title("Transaksi intercompany"),
                        self.transactions_container,
                    ],
                ),
            ],
        )
        self.render()

    # ------------------------------------------------------------------
    # Layout
    # ------------------------------------------------------------------
    def _build_header(self) -> ft.Column:
        return ft.Column(
            spacing=10,
            controls=[
                ft.Row(
                    spacing=10,
                    controls=[
                        ft.Icon(ft.Icons.SWAP_HORIZ, color=AppColors.PRIMARY, size=24),
                        ft.Text(
                            "Rekonsiliasi Intercompany",
                            size=20,
                            weight=ft.FontWeight.BOLD,
                        ),
                    ],
                ),
                ft.Row(
                    wrap=True,
                    spacing=10,
                    vertical_alignment=ft.CrossAxisAlignment.CENTER,
                    controls=[
                        self.group_dropdown,
                        self.as_of_field,
                        self.apply_button,
                        self.refresh_button,
                        self.progress,
                        self.new_button,
                        self.reconcile_button,
                        self.eliminate_button,
                    ],
                ),
            ],
        )

    def _build_summary(self) -> ft.Row:
        return ft.Row(
            spacing=12,
            controls=[
                self._summary_card("Status rekonsiliasi", self.status_value),
                self._summary_card("Total selisih", self.difference_value),
                self._summary_card("Transaksi terbuka", self.open_value),
                self._summary_card("Mata uang grup", self.currency_value),
            ],
        )

    @staticmethod
    def _summary_card(label: str, value: ft.Control) -> ft.Container:
        return ft.Container(
            expand=True,
            bgcolor=AppColors.CARD_BG,
            border_radius=8,
            border=ft.Border.all(1, AppColors.CARD_BORDER),
            padding=12,
            content=ft.Column(
                spacing=2,
                controls=[
                    ft.Text(label, size=11, color=AppColors.TEXT_MUTED),
                    value,
                ],
            ),
        )

    @staticmethod
    def _section_title(label: str) -> ft.Text:
        return ft.Text(
            label, size=15, weight=ft.FontWeight.BOLD, color=AppColors.TEXT_PRIMARY
        )

    @staticmethod
    def _scroll_card(controls: List[ft.Control]) -> ft.Container:
        return ft.Container(
            expand=True,
            bgcolor=AppColors.CARD_BG,
            border_radius=8,
            border=ft.Border.all(1, AppColors.CARD_BORDER),
            padding=10,
            content=ft.Column(
                expand=True,
                scroll=ft.ScrollMode.AUTO,
                controls=controls,
            ),
        )

    @staticmethod
    def _table(columns: List[str]) -> ft.DataTable:
        return ft.DataTable(
            columns=[ft.DataColumn(ft.Text(label)) for label in columns],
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

    @staticmethod
    def _badge(label: str, bgcolor) -> ft.Control:
        return ft.Container(
            content=ft.Text(label, size=11, color=AppColors.TEXT_ON_DARK),
            bgcolor=bgcolor,
            padding=ft.Padding.symmetric(horizontal=8, vertical=3),
            border_radius=10,
            alignment=ft.Alignment.CENTER,
        )

    @staticmethod
    def _money(value: Decimal) -> str:
        return f"{value:,.4f}"

    # ------------------------------------------------------------------
    # Rendering
    # ------------------------------------------------------------------
    def render(self) -> None:
        self._update_filters()
        self._update_banner()
        self._update_summary()
        self._update_reconciliation()
        self._update_transactions()
        try:
            self.update()
        except RuntimeError:
            pass

    def _update_filters(self) -> None:
        state = self.state
        self.group_dropdown.options = [
            ft.dropdown.Option(key=str(group.id), text=group.label)
            for group in state.groups
        ]
        self.group_dropdown.value = (
            str(state.selected_group_id) if state.selected_group_id else None
        )
        self.group_dropdown.disabled = not state.groups
        if self.as_of_field.value != state.as_of_date:
            self.as_of_field.value = state.as_of_date
        self.as_of_field.disabled = not state.groups
        self.apply_button.disabled = not state.groups
        self.new_button.disabled = state.selected_group_id is None
        self.reconcile_button.disabled = state.selected_group_id is None
        self.eliminate_button.disabled = state.selected_group_id is None
        self.refresh_button.disabled = state.is_loading
        self.progress.visible = state.is_loading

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
            message = self.state.success_message
            if self.state.eliminated_rows:
                message = (
                    f"{message} {self.state.eliminated_rows} transaksi ditandai "
                    "tereliminasi."
                )
            self.banner.content.value = message
            self.banner.content.color = AppColors.SUCCESS
        else:
            self.banner.visible = False

    def _update_summary(self) -> None:
        balanced = self.state.is_reconciled
        self.status_value.value = "Seimbang" if balanced else "Ada selisih"
        self.status_value.color = (
            AppColors.SUCCESS if balanced else AppColors.ERROR
        )
        self.difference_value.value = self._money(self.state.difference_total)
        self.difference_value.color = (
            AppColors.SUCCESS if balanced else AppColors.ERROR
        )
        self.open_value.value = str(self.state.open_count)
        self.currency_value.value = self.state.reporting_currency or "-"

    def _update_reconciliation(self) -> None:
        if not self.state.reconciliations:
            self.reconciliation_container.content.controls = [
                self.reconciliation_empty
            ]
            return
        self.reconciliation_table.rows = [
            self._reconciliation_row(line)
            for line in self.state.reconciliations
        ]
        self.reconciliation_container.content.controls = [
            self.reconciliation_table
        ]

    def _update_transactions(self) -> None:
        if not self.state.transactions:
            self.transactions_container.content.controls = [
                self.transactions_empty
            ]
            return
        self.transactions_table.rows = [
            self._transaction_row(transaction)
            for transaction in self.state.transactions
        ]
        self.transactions_container.content.controls = [self.transactions_table]

    def _reconciliation_row(self, line: ReconciliationSnapshot) -> ft.DataRow:
        return ft.DataRow(
            cells=[
                ft.DataCell(ft.Text(line.pair_label)),
                ft.DataCell(ft.Text(self._money(line.first_to_second))),
                ft.DataCell(ft.Text(self._money(line.second_to_first))),
                ft.DataCell(
                    ft.Text(
                        self._money(line.difference),
                        color=(
                            AppColors.SUCCESS
                            if line.is_reconciled
                            else AppColors.ERROR
                        ),
                    )
                ),
                ft.DataCell(
                    self._badge(
                        "Seimbang" if line.is_reconciled else "Selisih",
                        AppColors.ACTIVE_BG
                        if line.is_reconciled
                        else AppColors.DANGER,
                    )
                ),
                ft.DataCell(ft.Text(str(line.transaction_count))),
            ]
        )

    def _transaction_row(self, row: TransactionSnapshot) -> ft.DataRow:
        action = (
            ft.IconButton(
                icon=ft.Icons.UNDO,
                tooltip="Batalkan eliminasi",
                icon_size=18,
                on_click=lambda _, item=row: self._confirm_reopen(item),
            )
            if row.is_eliminated
            else ft.Text("-")
        )
        return ft.DataRow(
            cells=[
                ft.DataCell(ft.Text(row.transaction_date.isoformat())),
                ft.DataCell(ft.Text(row.doc_type_label)),
                ft.DataCell(ft.Text(row.doc_number)),
                ft.DataCell(ft.Text(row.from_label)),
                ft.DataCell(ft.Text(row.to_label)),
                ft.DataCell(ft.Text(self._money(row.amount))),
                ft.DataCell(ft.Text(row.currency)),
                ft.DataCell(ft.Text(self._money(row.amount_in_group_ccy))),
                ft.DataCell(
                    self._badge(
                        "Tereliminasi" if row.is_eliminated else "Terbuka",
                        AppColors.INACTIVE_BG
                        if row.is_eliminated
                        else AppColors.SUCCESS_ACTION,
                    )
                ),
                ft.DataCell(action),
            ]
        )

    # ------------------------------------------------------------------
    # Intent handlers
    # ------------------------------------------------------------------
    def _on_group_select(self, event: ft.ControlEvent) -> None:
        value = event.control.value
        self.logic.select_group(UUID(value) if value else None)

    def _apply_as_of(self) -> None:
        self.logic.set_as_of_date(self.as_of_field.value or "")

    @staticmethod
    def _uuid_or_none(value: Optional[str]) -> Optional[UUID]:
        """Dropdown values are strings; ``None``/``""`` means no selection."""
        return UUID(value) if value else None

    # ------------------------------------------------------------------
    # Dialogs
    # ------------------------------------------------------------------
    def _open_transaction_dialog(self) -> None:
        if self.state.selected_group_id is None:
            return

        entity_options = [
            ft.dropdown.Option(key=str(entity.id), text=entity.label)
            for entity in self.state.entities
        ]
        from_dropdown = ft.Dropdown(
            label="Entitas asal",
            options=entity_options,
            border=ft.OutlineInputBorder(),
        )
        to_dropdown = ft.Dropdown(
            label="Entitas tujuan",
            options=entity_options,
            border=ft.OutlineInputBorder(),
        )
        date_field = ft.TextField(
            label="Tanggal (YYYY-MM-DD)",
            value=date.today().isoformat(),
            border=ft.OutlineInputBorder(),
        )
        type_dropdown = ft.Dropdown(
            label="Jenis dokumen",
            value=(
                self.state.doc_types[0].value
                if self.state.doc_types
                else "INVOICE"
            ),
            options=[
                ft.dropdown.Option(key=item.value, text=item.label)
                for item in self.state.doc_types
            ],
            border=ft.OutlineInputBorder(),
        )
        number_field = ft.TextField(
            label="Nomor dokumen", border=ft.OutlineInputBorder()
        )
        amount_field = ft.TextField(
            label="Nilai transaksi", border=ft.OutlineInputBorder()
        )
        currency_field = ft.TextField(
            label="Mata uang",
            value=self.state.reporting_currency or "IDR",
            border=ft.OutlineInputBorder(),
        )
        error_text = ft.Text("", color=AppColors.ERROR, size=12)

        def save(_: ft.ControlEvent) -> None:
            self.logic.record_transaction(
                from_entity_id=self._uuid_or_none(from_dropdown.value),
                to_entity_id=self._uuid_or_none(to_dropdown.value),
                transaction_date=date_field.value or "",
                doc_type=type_dropdown.value or "",
                doc_number=number_field.value or "",
                amount=amount_field.value or "",
                currency=currency_field.value or "",
            )
            if self.state.error_message:
                error_text.value = self.state.error_message
                dialog.update()
            else:
                self._close_dialog()

        dialog = ft.AlertDialog(
            modal=True,
            title=ft.Text(
                f"Transaksi Intercompany — {self.state.selected_group_label}"
            ),
            content=ft.Column(
                tight=True,
                width=440,
                spacing=12,
                controls=[
                    from_dropdown,
                    to_dropdown,
                    date_field,
                    type_dropdown,
                    number_field,
                    amount_field,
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

    def _confirm_eliminate(self) -> None:
        def confirm(_: ft.ControlEvent) -> None:
            self.logic.eliminate()
            self._close_dialog()

        self._confirm(
            "Eliminasi Intercompany",
            "Eliminasi otomatis semua transaksi yang sudah seimbang pada grup "
            f"'{self.state.selected_group_label}'? Konsolidasi tetap diblokir "
            "bila masih ada selisih rekonsiliasi.",
            confirm,
        )

    def _confirm_reopen(self, row: TransactionSnapshot) -> None:
        def confirm(_: ft.ControlEvent) -> None:
            self.logic.reopen_transaction(row.id)
            self._close_dialog()

        self._confirm(
            "Batalkan Eliminasi",
            f"Buka kembali transaksi '{row.doc_number}' ({row.from_label} → "
            f"{row.to_label})? Transaksi akan muncul lagi di rekonsiliasi.",
            confirm,
        )

    def _confirm(self, title: str, message: str, on_confirm) -> None:
        dialog = ft.AlertDialog(
            modal=True,
            title=ft.Text(title),
            content=ft.Text(message),
            actions=[
                ft.Button(
                    content=ft.Text("Batal"), on_click=lambda _: self._close_dialog()
                ),
                ft.Button(
                    content=ft.Text("Lanjutkan"),
                    bgcolor=AppColors.PRIMARY,
                    color=AppColors.TEXT_ON_DARK,
                    on_click=on_confirm,
                ),
            ],
        )
        self._page.show_dialog(dialog)

    def _close_dialog(self) -> None:
        self._page.pop_dialog()




