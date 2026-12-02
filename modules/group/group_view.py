# ---- file: modules/group/group_view.py ----
"""Flet view for the Grup & Kepemilikan module.

The view only renders :class:`~modules.group.group_state.GroupState` and forwards
user intent to :class:`~modules.group.group_logic.GroupLogic` — no queries, no
business rules (``10-architecture.md``). Layout: the group list on the left, the
members of the selected group plus their calculated stakes on the right.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import List, Optional
from uuid import UUID

import flet as ft

from core.theme import AppColors
from modules.group.group_logic import GroupLogic
from modules.group.group_state import (
    EntityOption,
    GroupSnapshot,
    GroupState,
    MembershipSnapshot,
)


class GroupView(ft.Container):
    def __init__(self, page: ft.Page, state: GroupState, logic: GroupLogic) -> None:
        super().__init__(expand=True, bgcolor=AppColors.PAGE_BG, padding=20)
        self._page = page
        self.state = state
        self.logic = logic

        self.search_field = ft.TextField(
            label="Cari grup...",
            prefix_icon=ft.Icons.SEARCH,
            border=ft.OutlineInputBorder(),
            width=240,
            on_change=lambda e: self.logic.set_search(e.control.value or ""),
        )
        self.banner = ft.Container(
            visible=False,
            padding=10,
            border_radius=6,
            content=ft.Text("", size=12),
        )
        self.groups_table = self._build_groups_table()
        self.groups_empty = ft.Text(
            "Belum ada grup. Tambahkan grup konsolidasi terlebih dahulu.",
            size=13,
            color=AppColors.TEXT_MUTED,
            italic=True,
        )
        self.groups_container = self._scroll_card([self.groups_table])

        self.members_title = ft.Text(
            "Anggota grup",
            size=15,
            weight=ft.FontWeight.BOLD,
            color=AppColors.TEXT_PRIMARY,
        )
        self.members_table = self._build_members_table()
        self.members_empty = ft.Text(
            "Pilih grup untuk melihat anggotanya.",
            size=13,
            color=AppColors.TEXT_MUTED,
            italic=True,
        )
        self.members_container = self._scroll_card([self.members_empty])

        self.content = ft.Column(
            expand=True,
            spacing=14,
            controls=[
                self._build_header(),
                self.banner,
                ft.Row(
                    expand=True,
                    spacing=14,
                    vertical_alignment=ft.CrossAxisAlignment.START,
                    controls=[
                        ft.Column(
                            expand=3,
                            spacing=8,
                            controls=[
                                ft.Text(
                                    "Daftar grup pelaporan",
                                    size=15,
                                    weight=ft.FontWeight.BOLD,
                                    color=AppColors.TEXT_PRIMARY,
                                ),
                                self.groups_container,
                            ],
                        ),
                        ft.Column(
                            expand=2,
                            spacing=8,
                            controls=[
                                self._build_members_header(),
                                self.members_container,
                            ],
                        ),
                    ],
                ),
            ],
        )
        self.render()

    # ------------------------------------------------------------------
    # Layout
    # ------------------------------------------------------------------
    def _build_header(self) -> ft.Row:
        return ft.Row(
            alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
            controls=[
                ft.Row(
                    spacing=10,
                    controls=[
                        ft.Icon(ft.Icons.HUB, color=AppColors.PRIMARY, size=24),
                        ft.Text(
                            "Grup & Kepemilikan", size=20, weight=ft.FontWeight.BOLD
                        ),
                    ],
                ),
                ft.Row(
                    spacing=10,
                    controls=[
                        self.search_field,
                        ft.Button(
                            content=ft.Text("Grup Baru"),
                            icon=ft.Icons.ADD,
                            bgcolor=AppColors.PRIMARY,
                            color=AppColors.TEXT_ON_DARK,
                            on_click=lambda _: self._open_group_dialog(),
                        ),
                    ],
                ),
            ],
        )

    def _build_members_header(self) -> ft.Row:
        return ft.Row(
            alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
            controls=[
                self.members_title,
                ft.Row(
                    spacing=6,
                    controls=[
                        ft.Button(
                            content=ft.Text("Tambah Anggota"),
                            icon=ft.Icons.ADD_LINK,
                            on_click=lambda _: self._open_member_dialog(),
                        ),
                        ft.Button(
                            content=ft.Text("Hitung Ulang"),
                            icon=ft.Icons.CALCULATE,
                            bgcolor=AppColors.SUCCESS_ACTION,
                            color=AppColors.TEXT_ON_DARK,
                            on_click=lambda _: self._confirm_recalculate(),
                        ),
                    ],
                ),
            ],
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

    def _build_groups_table(self) -> ft.DataTable:
        return self._table(
            ["Kode", "Nama", "Tipe", "Induk", "Mata Uang", "Anggota", "Aksi"]
        )

    def _build_members_table(self) -> ft.DataTable:
        return self._table(
            ["Entitas", "Induk", "% Saham", "% Efektif", "Kendali", "Aksi"]
        )

    # ------------------------------------------------------------------
    # Rendering
    # ------------------------------------------------------------------
    def render(self) -> None:
        self._update_banner()
        self._update_groups()
        self._update_members()
        try:
            self.update()
        except RuntimeError:
            pass

    def _update_groups(self) -> None:
        if not self.state.groups:
            self.groups_container.content.controls = [self.groups_empty]
            return
        self.groups_table.rows = [
            self._build_group_row(group) for group in self.state.groups
        ]
        self.groups_container.content.controls = [self.groups_table]

    def _update_members(self) -> None:
        self.members_title.value = (
            f"Anggota grup: {self.state.selected_group_label}"
            if self.state.selected_group_label
            else "Anggota grup"
        )
        if not self.state.members:
            self.members_container.content.controls = [self.members_empty]
            return
        self.members_table.rows = [
            self._build_member_row(member) for member in self.state.members
        ]
        self.members_container.content.controls = [self.members_table]

    def _build_group_row(self, group: GroupSnapshot) -> ft.DataRow:
        highlighted = group.id == self.state.selected_group_id
        return ft.DataRow(
            cells=[
                ft.DataCell(ft.Text(group.code)),
                ft.DataCell(ft.Text(group.name)),
                ft.DataCell(self._badge(group.group_type, AppColors.PRIMARY)),
                ft.DataCell(ft.Text(group.parent_entity_label)),
                ft.DataCell(ft.Text(group.reporting_currency)),
                ft.DataCell(ft.Text(str(group.member_count))),
                ft.DataCell(self._group_actions(group, highlighted)),
            ]
        )

    def _build_member_row(self, member: MembershipSnapshot) -> ft.DataRow:
        return ft.DataRow(
            cells=[
                ft.DataCell(ft.Text(member.entity_label)),
                ft.DataCell(ft.Text(member.parent_entity_label)),
                ft.DataCell(ft.Text(self._format_pct(member.ownership_pct))),
                ft.DataCell(ft.Text(self._format_pct(member.effective_pct))),
                ft.DataCell(
                    self._badge(
                        "Ya" if member.has_control else "Tidak",
                        AppColors.ACTIVE_BG
                        if member.has_control
                        else AppColors.INACTIVE_BG,
                    )
                ),
                ft.DataCell(
                    ft.IconButton(
                        icon=ft.Icons.DELETE,
                        tooltip="Hapus anggota",
                        icon_color=AppColors.DANGER,
                        icon_size=18,
                        on_click=lambda _, m=member: self._confirm_delete_member(m),
                    )
                ),
            ]
        )

    def _group_actions(
        self, group: GroupSnapshot, highlighted: bool
    ) -> ft.Row:
        return ft.Row(
            spacing=0,
            controls=[
                ft.IconButton(
                    icon=ft.Icons.CHEVRON_RIGHT,
                    tooltip="Lihat anggota",
                    icon_color=(
                        AppColors.PRIMARY if highlighted else AppColors.TEXT_MUTED
                    ),
                    icon_size=18,
                    on_click=lambda _, g=group: self.logic.select_group(g.id),
                ),
                ft.IconButton(
                    icon=ft.Icons.EDIT,
                    tooltip="Ubah grup",
                    icon_size=18,
                    on_click=lambda _, g=group: self._open_group_dialog(g),
                ),
                ft.IconButton(
                    icon=ft.Icons.DELETE,
                    tooltip="Hapus grup",
                    icon_color=AppColors.DANGER,
                    icon_size=18,
                    on_click=lambda _, g=group: self._confirm_delete_group(g),
                ),
            ],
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
    def _format_pct(value: Decimal) -> str:
        return f"{value:,.3f}%"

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
            if self.state.updated_rows:
                message = f"{message} {self.state.updated_rows} baris diperbarui."
            self.banner.content.value = message
            self.banner.content.color = AppColors.SUCCESS
        else:
            self.banner.visible = False

    # ------------------------------------------------------------------
    # Dialogs
    # ------------------------------------------------------------------
    @staticmethod
    def _uuid_or_none(value: Optional[str]) -> Optional[UUID]:
        """Dropdown values are strings; ``""`` means 'no selection'."""
        return UUID(value) if value else None

    def _entity_options(self) -> List[ft.dropdown.Option]:
        return [
            ft.dropdown.Option(key=str(entity.id), text=entity.label)
            for entity in self.state.entities
        ]

    def _open_group_dialog(self, group: Optional[GroupSnapshot] = None) -> None:
        editing = group is not None
        code_field = ft.TextField(
            label="Kode",
            value=group.code if editing else "",
            disabled=editing,
            border=ft.OutlineInputBorder(),
        )
        name_field = ft.TextField(
            label="Nama grup",
            value=group.name if editing else "",
            border=ft.OutlineInputBorder(),
        )
        type_dropdown = ft.Dropdown(
            label="Tipe grup",
            value=group.group_type if editing else "LEGAL",
            options=[
                ft.dropdown.Option(key=value, text=value)
                for value in self.state.group_types
            ],
            border=ft.OutlineInputBorder(),
        )
        parent_dropdown = ft.Dropdown(
            label="Entitas induk (wajib untuk LEGAL)",
            value=(
                str(group.parent_entity_id)
                if editing and group.parent_entity_id is not None
                else ""
            ),
            options=[ft.dropdown.Option(key="", text="-")] + self._entity_options(),
            border=ft.OutlineInputBorder(),
        )
        currency_field = ft.TextField(
            label="Mata uang pelaporan",
            value=group.reporting_currency if editing else "IDR",
            border=ft.OutlineInputBorder(),
        )
        active_switch = ft.Switch(
            label="Aktif", value=group.is_active if editing else True
        )
        error_text = ft.Text("", color=AppColors.ERROR, size=12)

        def save(_: ft.ControlEvent) -> None:
            parent_id = self._uuid_or_none(parent_dropdown.value)
            if editing:
                self.logic.update_group(
                    group_id=group.id,
                    name=name_field.value or "",
                    group_type=type_dropdown.value or "LEGAL",
                    parent_entity_id=parent_id,
                    reporting_currency=currency_field.value or "",
                    is_active=active_switch.value,
                )
            else:
                self.logic.create_group(
                    code=code_field.value or "",
                    name=name_field.value or "",
                    group_type=type_dropdown.value or "LEGAL",
                    parent_entity_id=parent_id,
                    reporting_currency=currency_field.value or "",
                    is_active=active_switch.value,
                )
            if self.state.error_message:
                error_text.value = self.state.error_message
                dialog.update()
            else:
                self._close_dialog()

        dialog = ft.AlertDialog(
            modal=True,
            title=ft.Text("Ubah Grup" if editing else "Grup Baru"),
            content=ft.Column(
                tight=True,
                width=420,
                spacing=12,
                controls=[
                    code_field,
                    name_field,
                    type_dropdown,
                    parent_dropdown,
                    currency_field,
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

    def _open_member_dialog(self) -> None:
        if self.state.selected_group_id is None:
            return
        entity_dropdown = ft.Dropdown(
            label="Entitas anggota",
            options=self._entity_options(),
            border=ft.OutlineInputBorder(),
        )
        parent_dropdown = ft.Dropdown(
            label="Entitas induk (opsional)",
            value="",
            options=[ft.dropdown.Option(key="", text="-")] + self._entity_options(),
            border=ft.OutlineInputBorder(),
        )
        pct_field = ft.TextField(
            label="Persentase kepemilikan (%)",
            value="100",
            border=ft.OutlineInputBorder(),
        )
        start_field = ft.TextField(
            label="Mulai berlaku (YYYY-MM-DD)",
            value=date.today().isoformat(),
            border=ft.OutlineInputBorder(),
        )
        end_field = ft.TextField(
            label="Berakhir (opsional)",
            border=ft.OutlineInputBorder(),
        )
        error_text = ft.Text("", color=AppColors.ERROR, size=12)

        def save(_: ft.ControlEvent) -> None:
            self.logic.add_member(
                member_entity_id=self._uuid_or_none(entity_dropdown.value),
                parent_entity_id=self._uuid_or_none(parent_dropdown.value),
                ownership_pct=pct_field.value or "",
                effective_from=start_field.value or "",
                effective_to=end_field.value or "",
            )
            if self.state.error_message:
                error_text.value = self.state.error_message
                dialog.update()
            else:
                self._close_dialog()

        dialog = ft.AlertDialog(
            modal=True,
            title=ft.Text(f"Tambah Anggota — {self.state.selected_group_label}"),
            content=ft.Column(
                tight=True,
                width=420,
                spacing=12,
                controls=[
                    entity_dropdown,
                    parent_dropdown,
                    pct_field,
                    start_field,
                    end_field,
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

    def _confirm_delete_group(self, group: GroupSnapshot) -> None:
        def confirm(_: ft.ControlEvent) -> None:
            self.logic.delete_group(group.id)
            self._close_dialog()

        self._confirm(
            "Hapus Grup",
            f"Yakin ingin menghapus grup '{group.code} — {group.name}'? "
            "Seluruh anggota grup juga akan terhapus.",
            confirm,
        )

    def _confirm_delete_member(self, member: MembershipSnapshot) -> None:
        def confirm(_: ft.ControlEvent) -> None:
            self.logic.remove_member(member.id)
            self._close_dialog()

        self._confirm(
            "Hapus Anggota",
            f"Keluarkan '{member.entity_label}' dari grup ini?",
            confirm,
        )

    def _confirm_recalculate(self) -> None:
        def confirm(_: ft.ControlEvent) -> None:
            self.logic.recalculate_ownership()
            self._close_dialog()

        self._confirm(
            "Hitung Ulang Kepemilikan",
            "Hitung ulang effective %, control %, dan flag kendali untuk "
            "seluruh baris kepemilikan entitas anggota grup ini?",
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




