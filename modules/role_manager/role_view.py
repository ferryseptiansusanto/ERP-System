from __future__ import annotations

from typing import List

import flet as ft
from core.theme import AppColors

from modules.role_manager.role_logic import RoleLogic
from modules.role_manager.role_state import PermissionItem, RoleItem, RoleState


class RoleView(ft.Container):
    def __init__(self, page: ft.Page, state: RoleState, logic: RoleLogic) -> None:
        super().__init__(expand=True, bgcolor=AppColors.PAGE_BG, padding=20)
        self._page = page
        self.state = state
        self.logic = logic

        self.search_field = ft.TextField(
            label="Cari role / permission...",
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

        self.role_table = ft.DataTable(
            columns=self._role_columns(),
            rows=[],
            heading_row_color=AppColors.TABLE_HEADER_BG,
            heading_text_style=ft.TextStyle(color=AppColors.TABLE_HEADER_TEXT, weight=ft.FontWeight.BOLD, size=12),
            data_text_style=ft.TextStyle(color=AppColors.TABLE_ROW_TEXT, size=12),
            column_spacing=14,
        )
        self.roles_empty = ft.Text(
            "Belum ada data role.", size=13, color=AppColors.TEXT_MUTED, italic=True
        )
        self.roles_container = ft.Container(
            expand=True,
            bgcolor=AppColors.CARD_BG,
            border_radius=8,
            border=ft.Border.all(1, AppColors.CARD_BORDER),
            padding=10,
            content=ft.Column(
                expand=True,
                scroll=ft.ScrollMode.AUTO,
                controls=[self.role_table],
            ),
        )

        self.permission_table = ft.DataTable(
            columns=self._permission_columns(),
            rows=[],
            heading_row_color=AppColors.TABLE_HEADER_BG,
            heading_text_style=ft.TextStyle(color=AppColors.TABLE_HEADER_TEXT, weight=ft.FontWeight.BOLD, size=12),
            data_text_style=ft.TextStyle(color=AppColors.TABLE_ROW_TEXT, size=12),
            column_spacing=14,
        )
        self.permissions_empty = ft.Text(
            "Belum ada data permission.",
            size=13,
            color=AppColors.TEXT_MUTED,
            italic=True,
        )
        self.permissions_container = ft.Container(
            expand=True,
            bgcolor=AppColors.CARD_BG,
            border_radius=8,
            border=ft.Border.all(1, AppColors.CARD_BORDER),
            padding=10,
            content=ft.Column(
                expand=True,
                scroll=ft.ScrollMode.AUTO,
                controls=[self.permission_table],
            ),
        )

        header = ft.Row(
            alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
            controls=[
                ft.Row(
                    controls=[
                        ft.Icon(ft.Icons.BADGE, color=AppColors.PRIMARY, size=24),
                        ft.Text(
                            "Role & Permission", size=20, weight=ft.FontWeight.BOLD
                        ),
                    ],
                    spacing=10,
                ),
                ft.Row(
                    controls=[
                        self.search_field,
                        ft.IconButton(
                            icon=ft.Icons.REFRESH,
                            tooltip="Muat ulang",
                            icon_color=AppColors.PRIMARY,
                            on_click=lambda _: self.logic.refresh(),
                        ),
                    ],
                    spacing=8,
                ),
            ],
        )

        roles_panel = ft.Container(
            expand=1,
            bgcolor=AppColors.CARD_BG,
            border_radius=8,
            border=ft.Border.all(1, AppColors.CARD_BORDER),
            padding=14,
            content=ft.Column(
                expand=True,
                spacing=10,
                controls=[
                    ft.Row(
                        alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                        controls=[
                            ft.Text("Roles", size=16, weight=ft.FontWeight.BOLD),
                            ft.Button(
                                content=ft.Text("Tambah Role"),
                                icon=ft.Icons.ADD,
                                bgcolor=AppColors.PRIMARY,
                                color=AppColors.TEXT_ON_DARK,
                                on_click=lambda _: self._open_create_role_dialog(),
                            ),
                        ],
                    ),
                    self.roles_container,
                ],
            ),
        )

        permissions_panel = ft.Container(
            expand=1,
            bgcolor=AppColors.CARD_BG,
            border_radius=8,
            border=ft.Border.all(1, AppColors.CARD_BORDER),
            padding=14,
            content=ft.Column(
                expand=True,
                spacing=10,
                controls=[
                    ft.Row(
                        alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                        controls=[
                            ft.Text(
                                "Permissions", size=16, weight=ft.FontWeight.BOLD
                            ),
                            ft.Button(
                                content=ft.Text("Tambah Permission"),
                                icon=ft.Icons.ADD,
                                bgcolor=AppColors.PRIMARY,
                                color=AppColors.TEXT_ON_DARK,
                                on_click=lambda _: self._open_create_permission_dialog(),
                            ),
                        ],
                    ),
                    self.permissions_container,
                ],
            ),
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
                    controls=[roles_panel, permissions_panel],
                ),
            ],
        )

        self.render()

    # ------------------------------------------------------------------
    # Rendering
    # ------------------------------------------------------------------
    def render(self) -> None:
        self._update_banner()
        self._update_roles_table()
        self._update_permissions_table()
        try:
            self.update()
        except RuntimeError:
            pass

    def _role_columns(self) -> List[ft.DataColumn]:
        return [
            ft.DataColumn(ft.Text("Role")),
            ft.DataColumn(ft.Text("Kode")),
            ft.DataColumn(ft.Text("Deskripsi")),
            ft.DataColumn(ft.Text("Permission")),
            ft.DataColumn(ft.Text("Status")),
            ft.DataColumn(ft.Text("Aksi")),
        ]

    def _permission_columns(self) -> List[ft.DataColumn]:
        return [
            ft.DataColumn(ft.Text("Kode")),
            ft.DataColumn(ft.Text("Modul")),
            ft.DataColumn(ft.Text("Deskripsi")),
            ft.DataColumn(ft.Text("Aksi")),
        ]

    def _update_roles_table(self) -> None:
        if not self.state.roles:
            self.roles_container.content.controls = [self.roles_empty]
            return
        self.role_table.rows = [self._build_role_row(role) for role in self.state.roles]
        self.roles_container.content.controls = [self.role_table]

    def _update_permissions_table(self) -> None:
        if not self.state.permissions:
            self.permissions_container.content.controls = [self.permissions_empty]
            return
        self.permission_table.rows = [
            self._build_permission_row(permission)
            for permission in self.state.permissions
        ]
        self.permissions_container.content.controls = [self.permission_table]

    def _build_role_row(self, role: RoleItem) -> ft.DataRow:
        return ft.DataRow(
            cells=[
                ft.DataCell(ft.Text(role.name)),
                ft.DataCell(ft.Text(role.code)),
                ft.DataCell(ft.Text(role.description or "-")),
                ft.DataCell(ft.Text(str(role.permission_count))),
                ft.DataCell(self._status_badge(role.is_active)),
                ft.DataCell(self._role_actions(role)),
            ]
        )

    def _build_permission_row(self, permission: PermissionItem) -> ft.DataRow:
        return ft.DataRow(
            cells=[
                ft.DataCell(ft.Text(permission.code)),
                ft.DataCell(ft.Text(permission.module_name)),
                ft.DataCell(ft.Text(permission.description or "-")),
                ft.DataCell(self._permission_actions(permission)),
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

    def _role_actions(self, role: RoleItem) -> ft.Row:
        return ft.Row(
            spacing=0,
            controls=[
                ft.IconButton(
                    icon=ft.Icons.LOCK,
                    tooltip="Kelola Permission",
                    icon_size=18,
                    on_click=lambda _, r=role: self._open_manage_permissions_dialog(r),
                ),
                ft.IconButton(
                    icon=ft.Icons.EDIT,
                    tooltip="Ubah",
                    icon_size=18,
                    on_click=lambda _, r=role: self._open_edit_role_dialog(r),
                ),
                ft.IconButton(
                    icon=ft.Icons.DELETE,
                    tooltip="Hapus",
                    icon_color=AppColors.DANGER,
                    icon_size=18,
                    on_click=lambda _, r=role: self._confirm_delete_role(r),
                ),
            ],
        )

    def _permission_actions(self, permission: PermissionItem) -> ft.Row:
        return ft.Row(
            spacing=0,
            controls=[
                ft.IconButton(
                    icon=ft.Icons.EDIT,
                    tooltip="Ubah",
                    icon_size=18,
                    on_click=lambda _, p=permission: self._open_edit_permission_dialog(p),
                ),
                ft.IconButton(
                    icon=ft.Icons.DELETE,
                    tooltip="Hapus",
                    icon_color=AppColors.DANGER,
                    icon_size=18,
                    on_click=lambda _, p=permission: self._confirm_delete_permission(p),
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
    # Role dialogs
    # ------------------------------------------------------------------
    def _open_create_role_dialog(self) -> None:
        code_field = ft.TextField(label="Kode", border=ft.OutlineInputBorder())
        name_field = ft.TextField(label="Nama", border=ft.OutlineInputBorder())
        description_field = ft.TextField(
            label="Deskripsi", border=ft.OutlineInputBorder(), multiline=True
        )
        error_text = ft.Text("", color=AppColors.ERROR, size=12)

        def save(_: ft.ControlEvent) -> None:
            self.logic.create_role(
                code=code_field.value or "",
                name=name_field.value or "",
                description=description_field.value or "",
            )
            if self.state.error_message:
                error_text.value = self.state.error_message
                dialog.update()
            else:
                self._close_dialog()

        dialog = ft.AlertDialog(
            modal=True,
            title=ft.Text("Tambah Role"),
            content=ft.Column(
                tight=True,
                width=360,
                spacing=12,
                controls=[
                    code_field,
                    name_field,
                    description_field,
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

    def _open_edit_role_dialog(self, role: RoleItem) -> None:
        name_field = ft.TextField(
            label="Nama", value=role.name, border=ft.OutlineInputBorder()
        )
        description_field = ft.TextField(
            label="Deskripsi",
            value=role.description,
            border=ft.OutlineInputBorder(),
            multiline=True,
        )
        active_switch = ft.Switch(label="Aktif", value=role.is_active)
        error_text = ft.Text("", color=AppColors.ERROR, size=12)

        def save(_: ft.ControlEvent) -> None:
            self.logic.update_role(
                role_id=role.id,
                name=name_field.value or "",
                description=description_field.value or "",
                is_active=active_switch.value,
            )
            if self.state.error_message:
                error_text.value = self.state.error_message
                dialog.update()
            else:
                self._close_dialog()

        dialog = ft.AlertDialog(
            modal=True,
            title=ft.Text(f"Ubah Role: {role.name}"),
            content=ft.Column(
                tight=True,
                width=360,
                spacing=12,
                controls=[
                    ft.Text(f"Kode: {role.code}", size=12, color=AppColors.TEXT_MUTED),
                    name_field,
                    description_field,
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

    def _confirm_delete_role(self, role: RoleItem) -> None:
        def confirm(_: ft.ControlEvent) -> None:
            self.logic.delete_role(role.id)
            self._close_dialog()

        dialog = ft.AlertDialog(
            modal=True,
            title=ft.Text("Konfirmasi Hapus"),
            content=ft.Text(f"Yakin ingin menghapus role '{role.name}'?"),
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

    def _open_manage_permissions_dialog(self, role: RoleItem) -> None:
        assigned_ids = set(self.logic.get_role_permission_ids(role.id))
        checkboxes: List[ft.Checkbox] = []

        for permission in self.state.permissions:
            checkboxes.append(
                ft.Checkbox(
                    label=f"{permission.code} ({permission.module_name})",
                    value=permission.id in assigned_ids,
                )
            )

        error_text = ft.Text("", color=AppColors.ERROR, size=12)

        def save(_: ft.ControlEvent) -> None:
            selected = [p.id for p, cb in zip(self.state.permissions, checkboxes) if cb.value]
            self.logic.sync_role_permissions(role.id, selected)
            if self.state.error_message:
                error_text.value = self.state.error_message
                dialog.update()
            else:
                self._close_dialog()

        content_controls: List[ft.Control] = (
            [ft.Column(checkboxes, scroll=ft.ScrollMode.AUTO, spacing=6)]
            if checkboxes
            else [ft.Text("Belum ada permission.", italic=True, size=12)]
        )
        content_controls.append(error_text)

        dialog = ft.AlertDialog(
            modal=True,
            title=ft.Text(f"Permission untuk Role: {role.name}"),
            content=ft.Column(
                tight=True,
                width=400,
                height=320,
                spacing=12,
                controls=content_controls,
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

    # ------------------------------------------------------------------
    # Permission dialogs
    # ------------------------------------------------------------------
    def _open_create_permission_dialog(self) -> None:
        code_field = ft.TextField(label="Kode", border=ft.OutlineInputBorder())
        module_field = ft.TextField(
            label="Modul", border=ft.OutlineInputBorder()
        )
        description_field = ft.TextField(
            label="Deskripsi", border=ft.OutlineInputBorder(), multiline=True
        )
        error_text = ft.Text("", color=AppColors.ERROR, size=12)

        def save(_: ft.ControlEvent) -> None:
            self.logic.create_permission(
                code=code_field.value or "",
                module_name=module_field.value or "",
                description=description_field.value or "",
            )
            if self.state.error_message:
                error_text.value = self.state.error_message
                dialog.update()
            else:
                self._close_dialog()

        dialog = ft.AlertDialog(
            modal=True,
            title=ft.Text("Tambah Permission"),
            content=ft.Column(
                tight=True,
                width=360,
                spacing=12,
                controls=[
                    code_field,
                    module_field,
                    description_field,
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

    def _open_edit_permission_dialog(self, permission: PermissionItem) -> None:
        code_field = ft.TextField(
            label="Kode", value=permission.code, border=ft.OutlineInputBorder()
        )
        module_field = ft.TextField(
            label="Modul",
            value=permission.module_name,
            border=ft.OutlineInputBorder(),
        )
        description_field = ft.TextField(
            label="Deskripsi",
            value=permission.description,
            border=ft.OutlineInputBorder(),
            multiline=True,
        )
        error_text = ft.Text("", color=AppColors.ERROR, size=12)

        def save(_: ft.ControlEvent) -> None:
            self.logic.update_permission(
                permission_id=permission.id,
                code=code_field.value or "",
                module_name=module_field.value or "",
                description=description_field.value or "",
            )
            if self.state.error_message:
                error_text.value = self.state.error_message
                dialog.update()
            else:
                self._close_dialog()

        dialog = ft.AlertDialog(
            modal=True,
            title=ft.Text(f"Ubah Permission: {permission.code}"),
            content=ft.Column(
                tight=True,
                width=360,
                spacing=12,
                controls=[
                    code_field,
                    module_field,
                    description_field,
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

    def _confirm_delete_permission(self, permission: PermissionItem) -> None:
        def confirm(_: ft.ControlEvent) -> None:
            self.logic.delete_permission(permission.id)
            self._close_dialog()

        dialog = ft.AlertDialog(
            modal=True,
            title=ft.Text("Konfirmasi Hapus"),
            content=ft.Text(f"Yakin ingin menghapus permission '{permission.code}'?"),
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
