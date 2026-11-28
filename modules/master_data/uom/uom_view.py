# ---- file: modules/master_data/uom/uom_view.py ----
from __future__ import annotations

from decimal import Decimal
from typing import List

import flet as ft

from core.theme import AppColors
from modules.master_data.uom.uom_logic import UomLogic
from modules.master_data.uom.uom_state import UomSnapshot, UomState


class UomView(ft.Container):
    def __init__(self, page: ft.Page, state: UomState, logic: UomLogic) -> None:
        super().__init__(expand=True, bgcolor=AppColors.PAGE_BG, padding=20)
        self._page = page
        self.state = state
        self.logic = logic

        self.search_field = ft.TextField(
            label="Cari satuan...",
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
            "Belum ada data satuan.",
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
                        ft.Icon(ft.Icons.STRAIGHTEN, color=AppColors.PRIMARY, size=24),
                        ft.Text(
                            "Satuan (UoM)", size=20, weight=ft.FontWeight.BOLD
                        ),
                    ],
                    spacing=10,
                ),
                ft.Row(
                    controls=[
                        self.search_field,
                        ft.Button(
                            content=ft.Text("Tambah Satuan"),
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
            ft.DataColumn(ft.Text("Rasio ke Dasar")),
            ft.DataColumn(ft.Text("Status")),
            ft.DataColumn(ft.Text("Aksi")),
        ]

    def _update_table(self) -> None:
        if not self.state.uoms:
            self.table_container.content.controls = [self.empty_text]
            return
        self.table.rows = [self._build_row(uom) for uom in self.state.uoms]
        self.table_container.content.controls = [self.table]

    def _build_row(self, uom: UomSnapshot) -> ft.DataRow:
        return ft.DataRow(
            cells=[
                ft.DataCell(ft.Text(uom.code)),
                ft.DataCell(ft.Text(uom.name)),
                ft.DataCell(ft.Text(self._format_ratio(uom.ratio_to_base))),
                ft.DataCell(self._status_badge(uom.is_active)),
                ft.DataCell(self._action_buttons(uom)),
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

    def _action_buttons(self, uom: UomSnapshot) -> ft.Row:
        return ft.Row(
            spacing=0,
            controls=[
                ft.IconButton(
                    icon=ft.Icons.EDIT,
                    tooltip="Ubah",
                    icon_size=18,
                    on_click=lambda _, u=uom: self._open_edit_dialog(u),
                ),
                ft.IconButton(
                    icon=ft.Icons.DELETE,
                    tooltip="Hapus",
                    icon_color=AppColors.DANGER,
                    icon_size=18,
                    on_click=lambda _, u=uom: self._confirm_delete(u),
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
    def _format_ratio(value: Decimal) -> str:
        return f"{value:.6f}".rstrip("0").rstrip(".")

    # ------------------------------------------------------------------
    # Dialogs
    # ------------------------------------------------------------------
    def _open_create_dialog(self) -> None:
        code_field = ft.TextField(label="Kode", border=ft.OutlineInputBorder())
        name_field = ft.TextField(label="Nama", border=ft.OutlineInputBorder())
        ratio_field = ft.TextField(
            label="Rasio ke Satuan Dasar", value="1", border=ft.OutlineInputBorder()
        )
        active_switch = ft.Switch(label="Aktif", value=True)
        error_text = ft.Text("", color=AppColors.ERROR, size=12)

        def save(_: ft.ControlEvent) -> None:
            self.logic.create_uom(
                code=code_field.value or "",
                name=name_field.value or "",
                ratio_to_base=ratio_field.value or "",
                is_active=active_switch.value,
            )
            if self.state.error_message:
                error_text.value = self.state.error_message
                dialog.update()
            else:
                self._close_dialog()

        dialog = ft.AlertDialog(
            modal=True,
            title=ft.Text("Tambah Satuan"),
            content=ft.Column(
                tight=True,
                width=360,
                spacing=12,
                controls=[
                    code_field,
                    name_field,
                    ratio_field,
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

    def _open_edit_dialog(self, uom: UomSnapshot) -> None:
        name_field = ft.TextField(
            label="Nama", value=uom.name, border=ft.OutlineInputBorder()
        )
        ratio_field = ft.TextField(
            label="Rasio ke Satuan Dasar",
            value=str(uom.ratio_to_base),
            border=ft.OutlineInputBorder(),
        )
        active_switch = ft.Switch(label="Aktif", value=uom.is_active)
        error_text = ft.Text("", color=AppColors.ERROR, size=12)

        def save(_: ft.ControlEvent) -> None:
            self.logic.update_uom(
                uom_id=uom.id,
                name=name_field.value or "",
                ratio_to_base=ratio_field.value or "",
                is_active=active_switch.value,
            )
            if self.state.error_message:
                error_text.value = self.state.error_message
                dialog.update()
            else:
                self._close_dialog()

        dialog = ft.AlertDialog(
            modal=True,
            title=ft.Text(f"Ubah Satuan: {uom.code}"),
            content=ft.Column(
                tight=True,
                width=360,
                spacing=12,
                controls=[
                    ft.Text(f"Kode: {uom.code}", size=12, color=AppColors.TEXT_MUTED),
                    name_field,
                    ratio_field,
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

    def _confirm_delete(self, uom: UomSnapshot) -> None:
        def confirm(_: ft.ControlEvent) -> None:
            self.logic.delete_uom(uom.id)
            self._close_dialog()

        dialog = ft.AlertDialog(
            modal=True,
            title=ft.Text("Konfirmasi Hapus"),
            content=ft.Text(f"Yakin ingin menghapus satuan '{uom.name}'?"),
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
