from __future__ import annotations

from typing import List, Optional
from uuid import UUID

import flet as ft

from core.theme import AppColors
from modules.master_data.company.company_logic import CompanyLogic
from modules.master_data.company.company_state import (
    BranchSnapshot,
    CompanySnapshot,
    CompanyState,
)


class CompanyView(ft.Container):
    def __init__(self, page: ft.Page, state: CompanyState, logic: CompanyLogic) -> None:
        super().__init__(expand=True, bgcolor=AppColors.PAGE_BG, padding=20)
        self._page = page
        self.state = state
        self.logic = logic
        self.search_field = ft.TextField(
            label="Cari perusahaan...",
            prefix_icon=ft.Icons.SEARCH,
            border=ft.OutlineInputBorder(),
            width=280,
            on_change=lambda event: self.logic.set_search(event.control.value or ""),
        )
        self.banner = ft.Container(
            visible=False,
            padding=10,
            border_radius=6,
            content=ft.Text("", size=12),
        )
        self.table = ft.DataTable(
            columns=[
                ft.DataColumn(ft.Text("Kode")),
                ft.DataColumn(ft.Text("Nama")),
                ft.DataColumn(ft.Text("NPWP")),
                ft.DataColumn(ft.Text("Mata Uang")),
                ft.DataColumn(ft.Text("Telepon")),
                ft.DataColumn(ft.Text("Email")),
                ft.DataColumn(ft.Text("Status")),
                ft.DataColumn(ft.Text("Aksi")),
            ],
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
            "Belum ada data perusahaan.",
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
        self.add_company_button = ft.Button(
            content=ft.Text("Tambah Perusahaan"),
            icon=ft.Icons.ADD,
            bgcolor=AppColors.PRIMARY,
            color=AppColors.TEXT_ON_DARK,
            on_click=lambda _: self._open_company_dialog(),
        )
        company_header = ft.Row(
            alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
            controls=[
                ft.Text("Daftar Perusahaan", size=16, weight=ft.FontWeight.BOLD),
                ft.Row(
                    controls=[self.search_field, self.add_company_button],
                    spacing=10,
                ),
            ],
        )
        self.company_panel = ft.Column(
            expand=True,
            spacing=12,
            controls=[company_header, self.table_container],
        )
        self.company_dropdown = ft.Dropdown(
            label="Perusahaan aktif",
            width=320,
            border=ft.OutlineInputBorder(),
            on_select=self._on_company_select,
        )
        self.add_branch_button = ft.Button(
            content=ft.Text("Tambah Cabang"),
            icon=ft.Icons.ADD,
            bgcolor=AppColors.PRIMARY,
            color=AppColors.TEXT_ON_DARK,
            on_click=lambda _: self._open_branch_dialog(),
        )
        self.branch_table = ft.DataTable(
            columns=[
                ft.DataColumn(ft.Text("Kode")),
                ft.DataColumn(ft.Text("Nama Cabang")),
                ft.DataColumn(ft.Text("Status")),
                ft.DataColumn(ft.Text("Aksi")),
            ],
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
        self.empty_branch_text = ft.Text(
            "Belum ada cabang untuk perusahaan ini.",
            size=13,
            color=AppColors.TEXT_MUTED,
            italic=True,
        )
        self.branch_table_container = ft.Container(
            expand=True,
            bgcolor=AppColors.CARD_BG,
            border_radius=8,
            border=ft.Border.all(1, AppColors.CARD_BORDER),
            padding=10,
            content=ft.Column(
                expand=True,
                scroll=ft.ScrollMode.AUTO,
                controls=[self.branch_table],
            ),
        )
        self.branch_panel = ft.Column(
            expand=True,
            spacing=12,
            controls=[
                ft.Row(
                    alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                    controls=[self.company_dropdown, self.add_branch_button],
                ),
                self.branch_table_container,
            ],
        )
        self.tab_bar = ft.TabBar(
            tabs=[
                ft.Tab(label="Perusahaan"),
                ft.Tab(label="Cabang"),
            ],
        )
        self.tab_bar_view = ft.TabBarView(
            expand=True,
            controls=[self.company_panel, self.branch_panel],
        )
        self.tabs = ft.Tabs(
            content=ft.Column(
                expand=True,
                controls=[self.tab_bar, self.tab_bar_view],
            ),
            length=2,
            expand=True,
        )
        self.content = ft.Column(
            expand=True,
            spacing=14,
            controls=[
                ft.Row(
                    controls=[
                        ft.Icon(
                            ft.Icons.BUSINESS,
                            color=AppColors.PRIMARY,
                            size=24,
                        ),
                        ft.Text(
                            "Perusahaan & Cabang",
                            size=20,
                            weight=ft.FontWeight.BOLD,
                        ),
                    ],
                    spacing=10,
                ),
                self.banner,
                self.tabs,
            ],
        )
        self.render()

    def render(self) -> None:
        self._update_banner()
        self._update_table()
        self._update_branch_table()
        self._update_company_context()
        self.add_company_button.visible = self.state.can_create_company
        self.add_branch_button.visible = self.state.can_manage_selected_company
        try:
            self.update()
        except RuntimeError:
            pass

    def _update_table(self) -> None:
        if not self.state.companies:
            self.table_container.content.controls = [self.empty_text]
            return
        self.table.rows = [self._build_row(company) for company in self.state.companies]
        self.table_container.content.controls = [self.table]

    def _build_row(self, company: CompanySnapshot) -> ft.DataRow:
        return ft.DataRow(
            cells=[
                ft.DataCell(ft.Text(company.code)),
                ft.DataCell(ft.Text(company.name)),
                ft.DataCell(ft.Text(company.tax_id or "-")),
                ft.DataCell(ft.Text(company.currency_code)),
                ft.DataCell(ft.Text(company.phone or "-")),
                ft.DataCell(ft.Text(company.email or "-")),
                ft.DataCell(self._status_badge(company.is_active)),
                ft.DataCell(
                    self._action_buttons(
                        company,
                        can_delete=self.state.can_delete_company,
                    )
                    if company.can_manage or self.state.can_delete_company
                    else ft.Text("-")
                ),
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

    def _action_buttons(
        self, company: CompanySnapshot, can_delete: bool = False
    ) -> ft.Row:
        controls: List[ft.Control] = []
        if company.can_manage:
            controls.append(
                ft.IconButton(
                    icon=ft.Icons.EDIT,
                    tooltip="Ubah",
                    icon_size=18,
                    on_click=lambda _, item=company: self._open_company_dialog(item),
                )
            )
        if can_delete:
            controls.append(
                ft.IconButton(
                    icon=ft.Icons.DELETE,
                    tooltip="Hapus",
                    icon_color=AppColors.DANGER,
                    icon_size=18,
                    on_click=lambda _, item=company: self._confirm_delete(item),
                )
            )
        return ft.Row(
            spacing=0,
            controls=controls,
        )

    def _update_branch_table(self) -> None:
        if not self.state.branches:
            self.branch_table_container.content.controls = [self.empty_branch_text]
            return
        self.branch_table.rows = [
            self._build_branch_row(branch) for branch in self.state.branches
        ]
        self.branch_table_container.content.controls = [self.branch_table]

    def _build_branch_row(self, branch: BranchSnapshot) -> ft.DataRow:
        action: ft.Control = ft.Text("-")
        if branch.can_manage:
            action = ft.Row(
                spacing=0,
                controls=[
                    ft.IconButton(
                        icon=ft.Icons.EDIT,
                        tooltip="Ubah",
                        icon_size=18,
                        on_click=lambda _, item=branch: self._open_branch_dialog(item),
                    ),
                    ft.IconButton(
                        icon=ft.Icons.DELETE,
                        tooltip="Hapus",
                        icon_color=AppColors.DANGER,
                        icon_size=18,
                        on_click=lambda _, item=branch: self._confirm_delete_branch(
                            item
                        ),
                    ),
                ],
            )
        return ft.DataRow(
            cells=[
                ft.DataCell(ft.Text(branch.code)),
                ft.DataCell(ft.Text(branch.name)),
                ft.DataCell(self._status_badge(branch.is_active)),
                ft.DataCell(action),
            ]
        )

    def _update_company_context(self) -> None:
        self.company_dropdown.options = [
            ft.dropdown.Option(
                key=str(company.id),
                text=f"{company.code} - {company.name}",
            )
            for company in self.state.accessible_companies
        ]
        self.company_dropdown.value = (
            str(self.state.selected_company_id)
            if self.state.selected_company_id
            else None
        )

    def _on_company_select(self, event: ft.ControlEvent) -> None:
        value = event.control.value
        self.logic.select_company(UUID(value) if value else None)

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

    def _open_company_dialog(self, company: Optional[CompanySnapshot] = None) -> None:
        is_edit = company is not None
        code_field = ft.TextField(
            label="Kode",
            value=company.code if company else "",
            border=ft.OutlineInputBorder(),
        )
        name_field = ft.TextField(
            label="Nama",
            value=company.name if company else "",
            border=ft.OutlineInputBorder(),
        )
        tax_id_field = ft.TextField(
            label="NPWP",
            value=company.tax_id if company else "",
            border=ft.OutlineInputBorder(),
        )
        address_field = ft.TextField(
            label="Alamat",
            value=company.address if company else "",
            border=ft.OutlineInputBorder(),
        )
        phone_field = ft.TextField(
            label="Telepon",
            value=company.phone if company else "",
            border=ft.OutlineInputBorder(),
        )
        email_field = ft.TextField(
            label="Email",
            value=company.email if company else "",
            border=ft.OutlineInputBorder(),
        )
        currency_field = ft.TextField(
            label="Mata uang (kode ISO)",
            value=company.currency_code if company else "IDR",
            max_length=10,
            border=ft.OutlineInputBorder(),
        )
        active_switch = ft.Switch(
            label="Aktif",
            value=company.is_active if company else True,
        )
        error_text = ft.Text("", color=AppColors.ERROR, size=12)

        def save(_: ft.ControlEvent) -> None:
            values = {
                "code": code_field.value or "",
                "name": name_field.value or "",
                "tax_id": tax_id_field.value or "",
                "address": address_field.value or "",
                "phone": phone_field.value or "",
                "email": email_field.value or "",
                "currency_code": currency_field.value or "",
                "is_active": active_switch.value,
            }
            if company:
                self.logic.update_company(company_id=company.id, **values)
            else:
                self.logic.create_company(**values)
            if self.state.error_message:
                error_text.value = self.state.error_message
                dialog.update()
            else:
                self._close_dialog()

        dialog = ft.AlertDialog(
            modal=True,
            title=ft.Text("Ubah Perusahaan" if is_edit else "Tambah Perusahaan"),
            content=ft.Column(
                tight=True,
                width=420,
                spacing=10,
                scroll=ft.ScrollMode.AUTO,
                controls=[
                    code_field,
                    name_field,
                    tax_id_field,
                    address_field,
                    phone_field,
                    email_field,
                    currency_field,
                    active_switch,
                    error_text,
                ],
            ),
            actions=[
                ft.Button(
                    content=ft.Text("Batal"),
                    on_click=lambda _: self._close_dialog(),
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

    def _confirm_delete(self, company: CompanySnapshot) -> None:
        def confirm(_: ft.ControlEvent) -> None:
            self.logic.delete_company(company.id)
            self._close_dialog()

        dialog = ft.AlertDialog(
            modal=True,
            title=ft.Text("Konfirmasi Hapus"),
            content=ft.Text(
                f"Yakin ingin menghapus perusahaan '{company.name}'? "
                "Perusahaan yang masih memiliki data terkait tidak dapat dihapus."
            ),
            actions=[
                ft.Button(
                    content=ft.Text("Batal"),
                    on_click=lambda _: self._close_dialog(),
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

    def _open_branch_dialog(self, branch: Optional[BranchSnapshot] = None) -> None:
        is_edit = branch is not None
        code_field = ft.TextField(
            label="Kode",
            value=branch.code if branch else "",
            border=ft.OutlineInputBorder(),
        )
        name_field = ft.TextField(
            label="Nama Cabang",
            value=branch.name if branch else "",
            border=ft.OutlineInputBorder(),
        )
        active_switch = ft.Switch(
            label="Aktif",
            value=branch.is_active if branch else True,
        )
        error_text = ft.Text("", color=AppColors.ERROR, size=12)

        def save(_: ft.ControlEvent) -> None:
            if branch:
                self.logic.update_branch(
                    branch_id=branch.id,
                    code=code_field.value or "",
                    name=name_field.value or "",
                    is_active=active_switch.value,
                )
            else:
                self.logic.create_branch(
                    code=code_field.value or "",
                    name=name_field.value or "",
                    is_active=active_switch.value,
                )
            if self.state.error_message:
                error_text.value = self.state.error_message
                dialog.update()
            else:
                self._close_dialog()

        dialog = ft.AlertDialog(
            modal=True,
            title=ft.Text("Ubah Cabang" if is_edit else "Tambah Cabang"),
            content=ft.Column(
                tight=True,
                width=360,
                spacing=12,
                controls=[code_field, name_field, active_switch, error_text],
            ),
            actions=[
                ft.Button(
                    content=ft.Text("Batal"),
                    on_click=lambda _: self._close_dialog(),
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

    def _confirm_delete_branch(self, branch: BranchSnapshot) -> None:
        def confirm(_: ft.ControlEvent) -> None:
            self.logic.delete_branch(branch.id)
            self._close_dialog()

        dialog = ft.AlertDialog(
            modal=True,
            title=ft.Text("Konfirmasi Hapus"),
            content=ft.Text(
                f"Yakin ingin menghapus cabang '{branch.name}'? "
                "Cabang yang masih memiliki data terkait tidak dapat dihapus."
            ),
            actions=[
                ft.Button(
                    content=ft.Text("Batal"),
                    on_click=lambda _: self._close_dialog(),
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
