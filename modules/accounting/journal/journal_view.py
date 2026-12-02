# ---- file: modules/accounting/journal/journal_view.py ----
from __future__ import annotations
from uuid import UUID

from datetime import date
from decimal import Decimal
from typing import List, Optional

import flet as ft

from core.theme import AppColors
from modules.accounting.journal.journal_logic import JournalLogic
from modules.accounting.journal.journal_state import JournalSnapshot, JournalState


class JournalView(ft.Container):
    def __init__(
        self, page: ft.Page, state: JournalState, logic: JournalLogic
    ) -> None:
        super().__init__(expand=True, bgcolor=AppColors.PAGE_BG, padding=20)
        self._page = page
        self.state = state
        self.logic = logic

        self.search_field = ft.TextField(
            label="Cari jurnal...",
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
            "Belum ada data jurnal.",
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
                        ft.Icon(ft.Icons.RECEIPT_LONG, color=AppColors.PRIMARY, size=24),
                        ft.Text("Jurnal Umum", size=20, weight=ft.FontWeight.BOLD),
                    ],
                    spacing=10,
                ),
                ft.Row(
                    controls=[
                        self.search_field,
                        ft.Button(
                            content=ft.Text("Buat Jurnal"),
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
            ft.DataColumn(ft.Text("No. Jurnal")),
            ft.DataColumn(ft.Text("Tanggal")),
            ft.DataColumn(ft.Text("Jenis")),
            ft.DataColumn(ft.Text("Debit")),
            ft.DataColumn(ft.Text("Kredit")),
            ft.DataColumn(ft.Text("Status")),
            ft.DataColumn(ft.Text("Aksi")),
        ]

    def _update_table(self) -> None:
        if not self.state.entries:
            self.table_container.content.controls = [self.empty_text]
            return
        self.table.rows = [self._build_row(entry) for entry in self.state.entries]
        self.table_container.content.controls = [self.table]

    def _build_row(self, entry: JournalSnapshot) -> ft.DataRow:
        return ft.DataRow(
            cells=[
                ft.DataCell(ft.Text(entry.code)),
                ft.DataCell(ft.Text(entry.entry_date)),
                ft.DataCell(ft.Text(self._entry_kind(entry))),
                ft.DataCell(ft.Text(self._format_decimal(entry.total_debit))),
                ft.DataCell(ft.Text(self._format_decimal(entry.total_credit))),
                ft.DataCell(self._status_badge(entry.status)),
                ft.DataCell(self._action_buttons(entry)),
            ]
        )

    @staticmethod
    def _entry_kind(entry: JournalSnapshot) -> str:
        """Label an adjustment, and name the corrected period for a restatement."""
        if not entry.is_adjustment:
            return "Biasa"
        if entry.source_period:
            return f"Restatement {entry.source_period}"
        return "Penyesuaian"

    def _status_badge(self, status: str) -> ft.Control:
        is_done = status == "DONE"
        return ft.Container(
            content=ft.Text(
                "Posted" if is_done else status,
                size=11,
                color=AppColors.TEXT_ON_DARK,
            ),
            bgcolor=AppColors.ACTIVE_BG if is_done else ft.Colors.ORANGE_800,
            padding=ft.Padding.symmetric(horizontal=8, vertical=3),
            border_radius=10,
            alignment=ft.Alignment.CENTER,
        )

    def _action_buttons(self, entry: JournalSnapshot) -> ft.Row:
        return ft.Row(
            spacing=0,
            controls=[
                ft.IconButton(
                    icon=ft.Icons.DELETE,
                    disabled=not self.logic.can("delete"),
                    tooltip="Hapus",
                    icon_color=AppColors.DANGER,
                    icon_size=18,
                    on_click=lambda _, e=entry: self._confirm_delete(e),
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
    def _account_options(self) -> List[ft.dropdown.Option]:
        return [
            ft.dropdown.Option(
                key=str(account.id), text=f"{account.code} - {account.name}"
            )
            for account in self.state.accounts
        ]

    @staticmethod
    def _parse_optional_id(value: Optional[str]) -> Optional[UUID]:
        return UUID(value) if value else None

    # ------------------------------------------------------------------
    # Dialogs
    # ------------------------------------------------------------------
    def _open_create_dialog(self) -> None:
        code_field = ft.TextField(label="No. Jurnal", border=ft.OutlineInputBorder())
        date_field = ft.TextField(
            label="Tanggal (YYYY-MM-DD)",
            value=date.today().isoformat(),
            border=ft.OutlineInputBorder(),
        )
        note_field = ft.TextField(
            label="Catatan", border=ft.OutlineInputBorder(), multiline=True
        )
        adjustment_switch = ft.Switch(
            label="Jurnal penyesuaian", value=False
        )
        source_period_field = ft.TextField(
            label="Periode dikoreksi (YYYY-MM, opsional)",
            hint_text="Contoh: 2026-03",
            border=ft.OutlineInputBorder(),
        )
        lines_column = ft.Column(spacing=8)
        line_refs: List[dict] = []
        error_text = ft.Text("", color=AppColors.ERROR, size=12)

        def add_line_row() -> None:
            account_dropdown = ft.Dropdown(
                label="Akun",
                options=self._account_options(),
                expand=True,
                border=ft.OutlineInputBorder(),
            )
            debit_field = ft.TextField(
                label="Debit", value="0", width=140, border=ft.OutlineInputBorder()
            )
            credit_field = ft.TextField(
                label="Kredit", value="0", width=140, border=ft.OutlineInputBorder()
            )
            row = ft.Row(
                controls=[account_dropdown, debit_field, credit_field],
                spacing=10,
            )
            line_refs.append(
                {
                    "account": account_dropdown,
                    "debit": debit_field,
                    "credit": credit_field,
                }
            )
            lines_column.controls.append(row)
            dialog.update()

        add_line_row()
        add_line_row()

        def save(_: ft.ControlEvent) -> None:
            lines = [
                (
                    self._parse_optional_id(ref["account"].value),
                    ref["debit"].value or "",
                    ref["credit"].value or "",
                )
                for ref in line_refs
            ]
            self.logic.create_entry(
                code=code_field.value or "",
                entry_date=date_field.value or "",
                note=note_field.value or "",
                lines=lines,
                is_adjustment=bool(adjustment_switch.value)
                or bool((source_period_field.value or "").strip()),
                source_period=(
                    (source_period_field.value or "").strip() or None
                ),
            )
            if self.state.error_message:
                error_text.value = self.state.error_message
                dialog.update()
            else:
                self._close_dialog()

        dialog = ft.AlertDialog(
            modal=True,
            title=ft.Text("Buat Jurnal"),
            content=ft.Column(
                tight=True,
                width=560,
                spacing=12,
                controls=[
                    code_field,
                    date_field,
                    note_field,
                    adjustment_switch,
                    source_period_field,
                    ft.Text(
                        "Restatement dibukukan pada periode berikutnya; "
                        "tanggal jurnal harus berada di periode tersebut.",
                        size=10,
                        color=AppColors.TEXT_MUTED,
                    ),
                    ft.Text("Baris Jurnal", size=12, weight=ft.FontWeight.BOLD),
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

    def _confirm_delete(self, entry: JournalSnapshot) -> None:
        def confirm(_: ft.ControlEvent) -> None:
            self.logic.delete_entry(entry.id)
            self._close_dialog()

        dialog = ft.AlertDialog(
            modal=True,
            title=ft.Text("Konfirmasi Hapus"),
            content=ft.Text(f"Yakin ingin menghapus jurnal '{entry.code}'?"),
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
