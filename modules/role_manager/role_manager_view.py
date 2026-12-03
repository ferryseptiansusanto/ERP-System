from __future__ import annotations

from typing import Dict, List

import flet as ft
from core.theme import AppColors

from modules.role_manager.role_manager_logic import RoleLogic
from modules.role_manager.role_manager_state import (
    ModulePermissionRow,
    PermissionActionItem,
    RoleItem,
    RoleState,
    group_by_category,
)


class RoleView(ft.Container):
    def __init__(self, page: ft.Page, state: RoleState, logic: RoleLogic) -> None:
        super().__init__(expand=True, bgcolor=AppColors.PAGE_BG, padding=20)
        self._page = page
        self.state = state
        self.logic = logic

        self.search_field = ft.TextField(
            label="Cari role / modul / permission...",
            prefix_icon=ft.Icons.SEARCH,
            border=ft.OutlineInputBorder(),
            width=300,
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
            heading_text_style=ft.TextStyle(
                color=AppColors.TABLE_HEADER_TEXT,
                weight=ft.FontWeight.BOLD,
                size=12,
            ),
            data_text_style=ft.TextStyle(
                color=AppColors.TABLE_ROW_TEXT, size=12
            ),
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

        # Read-only catalog of every permission exposed by the installed
        # modules. Assignment is per role through the manage dialog.
        self.catalog_list = ft.Column(
            expand=True, spacing=10, scroll=ft.ScrollMode.AUTO
        )
        self.catalog_container = ft.Container(
            expand=True,
            bgcolor=AppColors.CARD_BG,
            border_radius=8,
            border=ft.Border.all(1, AppColors.CARD_BORDER),
            padding=10,
            content=self.catalog_list,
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
            expand=3,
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
                            ft.Column(
                                tight=True,
                                spacing=2,
                                controls=[
                                    ft.Text(
                                        "Roles",
                                        size=16,
                                        weight=ft.FontWeight.BOLD,
                                    ),
                                    ft.Text(
                                        "Gunakan ikon kunci untuk mengatur "
                                        "permission role.",
                                        size=11,
                                        color=AppColors.TEXT_MUTED,
                                    ),
                                ],
                            ),
                            ft.Button(
                                content=ft.Text("Tambah Role"),
                                icon=ft.Icons.ADD,
                                bgcolor=AppColors.PRIMARY,
                                color=AppColors.TEXT_ON_DARK,
                                disabled=not self.logic.can("create"),
                                on_click=lambda _: self._open_create_role_dialog(),
                            ),
                        ],
                    ),
                    self.roles_container,
                ],
            ),
        )

        permissions_panel = ft.Container(
            expand=2,
            bgcolor=AppColors.CARD_BG,
            border_radius=8,
            border=ft.Border.all(1, AppColors.CARD_BORDER),
            padding=14,
            content=ft.Column(
                expand=True,
                spacing=10,
                controls=[
                    ft.Column(
                        tight=True,
                        spacing=2,
                        controls=[
                            ft.Text(
                                "Katalog Permission",
                                size=16,
                                weight=ft.FontWeight.BOLD,
                            ),
                            ft.Text(
                                "Daftar tetap sesuai modul terpasang "
                                "(Lihat / Tambah / Ubah / Hapus).",
                                size=11,
                                color=AppColors.TEXT_MUTED,
                            ),
                        ],
                    ),
                    self.catalog_container,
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
        self._update_catalog()
        try:
            self.update()
        except RuntimeError:
            pass

    def _role_columns(self) -> List[ft.DataColumn]:
        return [
            ft.DataColumn(ft.Text("Role")),
            ft.DataColumn(ft.Text("Permission"), numeric=True),
            ft.DataColumn(ft.Text("Status")),
            ft.DataColumn(ft.Text("Aksi")),
        ]

    def _update_roles_table(self) -> None:
        if not self.state.roles:
            self.roles_container.content.controls = [self.roles_empty]
            return
        self.role_table.rows = [
            self._build_role_row(role) for role in self.state.roles
        ]
        self.roles_container.content.controls = [self.role_table]

    def _update_catalog(self) -> None:
        if not self.state.catalog:
            self.catalog_list.controls = [
                ft.Text(
                    "Belum ada permission pada katalog.",
                    size=12,
                    color=AppColors.TEXT_MUTED,
                    italic=True,
                )
            ]
            return

        controls: List[ft.Control] = []
        for category_title, rows in group_by_category(self.state.catalog):
            controls.append(
                ft.Text(
                    category_title,
                    size=12,
                    weight=ft.FontWeight.BOLD,
                    color=AppColors.TEXT_SECONDARY,
                )
            )
            controls.extend(
                self._build_catalog_row(row) for row in rows
            )
        self.catalog_list.controls = controls

    def _build_catalog_row(self, row: ModulePermissionRow) -> ft.Control:
        return ft.Container(
            padding=ft.Padding.symmetric(horizontal=10, vertical=8),
            border_radius=6,
            bgcolor=AppColors.SURFACE_ALT,
            content=ft.Column(
                tight=True,
                spacing=6,
                controls=[
                    ft.Text(
                        row.title,
                        size=12,
                        weight=ft.FontWeight.W_600,
                        color=AppColors.TEXT_PRIMARY,
                    ),
                    ft.Row(
                        wrap=True,
                        spacing=6,
                        run_spacing=6,
                        controls=[
                            self._action_badge(action)
                            for action in row.actions
                        ],
                    ),
                ],
            ),
        )

    def _action_badge(self, action: PermissionActionItem) -> ft.Control:
        in_use = action.role_count > 0
        return ft.Container(
            tooltip=action.code,
            bgcolor=AppColors.PRIMARY_LIGHT if in_use else AppColors.NEUTRAL_BG,
            padding=ft.Padding.symmetric(horizontal=8, vertical=3),
            border_radius=10,
            content=ft.Text(
                f"{action.label} · {action.role_count}",
                size=10,
                color=AppColors.PRIMARY_TEXT_ON_LIGHT
                if in_use
                else AppColors.TEXT_MUTED,
                weight=ft.FontWeight.W_500,
            ),
        )

    def _build_role_row(self, role: RoleItem) -> ft.DataRow:
        label = ft.Column(
            tight=True,
            spacing=1,
            controls=[
                ft.Text(role.name, size=12, weight=ft.FontWeight.W_600),
                ft.Text(role.code, size=10, color=AppColors.TEXT_MUTED),
                ft.Text(
                    f"Level {role.hierarchy_level} - {role.scope_type}",
                    size=10,
                    color=AppColors.TEXT_MUTED,
                ),
            ],
        )
        return ft.DataRow(
            cells=[
                ft.DataCell(
                    ft.Container(
                        content=label,
                        tooltip=role.description or role.name,
                    )
                ),
                ft.DataCell(ft.Text(str(role.permission_count))),
                ft.DataCell(self._status_badge(role.is_active)),
                ft.DataCell(self._role_actions(role)),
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
        # Only roles strictly below the acting level are editable.
        level = self.state.acting_level
        manageable = level == 0 or role.hierarchy_level > level
        can_update = manageable and self.logic.can("update")
        can_delete = manageable and self.logic.can("delete")
        return ft.Row(
            spacing=0,
            controls=[
                ft.IconButton(
                    icon=ft.Icons.LOCK,
                    tooltip="Kelola Permission",
                    icon_size=18,
                    disabled=not can_update,
                    on_click=lambda _, r=role: self._open_manage_permissions_dialog(r),
                ),
                ft.IconButton(
                    icon=ft.Icons.EDIT,
                    tooltip="Ubah",
                    icon_size=18,
                    disabled=not can_update,
                    on_click=lambda _, r=role: self._open_edit_role_dialog(r),
                ),
                ft.IconButton(
                    icon=ft.Icons.DELETE,
                    tooltip="Hapus",
                    icon_color=AppColors.DANGER,
                    icon_size=18,
                    disabled=not can_delete,
                    on_click=lambda _, r=role: self._confirm_delete_role(r),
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
        hierarchy_dropdown = ft.Dropdown(
            label="Level hierarki",
            value="4",
            options=[
                ft.dropdown.Option(key="1", text="1 - Holding"),
                ft.dropdown.Option(key="2", text="2 - Company"),
                ft.dropdown.Option(key="3", text="3 - Branch Admin"),
                ft.dropdown.Option(key="4", text="4 - Staff"),
            ],
        )
        scope_dropdown = ft.Dropdown(
            label="Cakupan",
            value="BRANCH",
            options=[
                ft.dropdown.Option(key="GLOBAL", text="GLOBAL"),
                ft.dropdown.Option(key="COMPANY", text="COMPANY"),
                ft.dropdown.Option(key="BRANCH", text="BRANCH"),
            ],
        )
        error_text = ft.Text("", color=AppColors.ERROR, size=12)

        def save(_: ft.ControlEvent) -> None:
            try:
                self.logic.create_role(
                    code=code_field.value or "",
                    name=name_field.value or "",
                    description=description_field.value or "",
                    hierarchy_level=int(hierarchy_dropdown.value or "4"),
                    scope_type=scope_dropdown.value or "BRANCH",
                )
            except ValueError as exc:
                error_text.value = str(exc)
                dialog.update()
                return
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
                    hierarchy_dropdown,
                    scope_dropdown,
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
        hierarchy_dropdown = ft.Dropdown(
            label="Level hierarki",
            value=str(role.hierarchy_level),
            options=[
                ft.dropdown.Option(key="1", text="1 - Holding"),
                ft.dropdown.Option(key="2", text="2 - Company"),
                ft.dropdown.Option(key="3", text="3 - Branch Admin"),
                ft.dropdown.Option(key="4", text="4 - Staff"),
            ],
        )
        scope_dropdown = ft.Dropdown(
            label="Cakupan",
            value=role.scope_type,
            options=[
                ft.dropdown.Option(key="GLOBAL", text="GLOBAL"),
                ft.dropdown.Option(key="COMPANY", text="COMPANY"),
                ft.dropdown.Option(key="BRANCH", text="BRANCH"),
            ],
        )
        active_switch = ft.Switch(label="Aktif", value=role.is_active)
        error_text = ft.Text("", color=AppColors.ERROR, size=12)

        def save(_: ft.ControlEvent) -> None:
            try:
                self.logic.update_role(
                    role_id=role.id,
                    name=name_field.value or "",
                    description=description_field.value or "",
                    is_active=bool(active_switch.value),
                    hierarchy_level=int(hierarchy_dropdown.value or "4"),
                    scope_type=scope_dropdown.value or "BRANCH",
                )
            except ValueError as exc:
                error_text.value = str(exc)
                dialog.update()
                return
            if self.state.error_message:
                error_text.value = self.state.error_message
                dialog.update()
            else:
                self._close_dialog()

        dialog = ft.AlertDialog(
            modal=True,
            title=ft.Text(f"Ubah Role: {role.code}"),
            content=ft.Column(
                tight=True,
                width=360,
                spacing=12,
                controls=[
                    name_field,
                    description_field,
                    hierarchy_dropdown,
                    scope_dropdown,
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

    # ------------------------------------------------------------------
    # Permission matrix dialog
    # ------------------------------------------------------------------
    def _open_manage_permissions_dialog(self, role: RoleItem) -> None:
        matrix = self.logic.get_permission_matrix(role.id)
        checkbox_map: Dict[int, ft.Checkbox] = {}
        sections: List[ft.Control] = []
        category_boxes: List[tuple[List[ft.Checkbox], ft.TextButton]] = []

        for category_title, rows in group_by_category(matrix):
            category_checkboxes: List[ft.Checkbox] = []
            select_toggle = ft.TextButton(content=ft.Text("Pilih semua", size=11))

            module_controls: List[ft.Control] = []
            for row in rows:
                action_boxes: List[ft.Checkbox] = []
                for action in row.actions:
                    if action.permission_id is None:
                        continue
                    box = ft.Checkbox(
                        label=action.label,
                        value=action.assigned,
                        tooltip=action.code,
                    )
                    checkbox_map[action.permission_id] = box
                    category_checkboxes.append(box)
                    action_boxes.append(box)
                module_controls.append(
                    ft.Container(
                        padding=ft.Padding.symmetric(horizontal=8, vertical=6),
                        border_radius=6,
                        bgcolor=AppColors.SURFACE_ALT,
                        content=ft.Column(
                            tight=True,
                            spacing=4,
                            controls=[
                                ft.Text(
                                    row.title,
                                    size=12,
                                    weight=ft.FontWeight.W_600,
                                    color=AppColors.TEXT_PRIMARY,
                                ),
                                ft.Row(
                                    wrap=True,
                                    spacing=4,
                                    run_spacing=4,
                                    controls=action_boxes,
                                ),
                            ],
                        ),
                    )
                )

            def toggle_category(
                _: ft.ControlEvent,
                boxes: List[ft.Checkbox] = category_checkboxes,
                button: ft.TextButton = select_toggle,
            ) -> None:
                target = not all(box.value for box in boxes)
                for box in boxes:
                    box.value = target
                button.content.value = (
                    "Kosongkan" if target else "Pilih semua"
                )
                dialog.update()

            select_toggle.on_click = toggle_category
            category_boxes.append((category_checkboxes, select_toggle))

            sections.append(
                ft.Container(
                    bgcolor=AppColors.CARD_BG,
                    border_radius=8,
                    border=ft.Border.all(1, AppColors.CARD_BORDER),
                    padding=10,
                    content=ft.Column(
                        tight=True,
                        spacing=8,
                        controls=[
                            ft.Row(
                                alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                                controls=[
                                    ft.Text(
                                        category_title,
                                        size=12,
                                        weight=ft.FontWeight.BOLD,
                                        color=AppColors.TEXT_SECONDARY,
                                    ),
                                    select_toggle,
                                ],
                            ),
                            *module_controls,
                        ],
                    ),
                )
            )

        error_text = ft.Text("", color=AppColors.ERROR, size=12)

        def save(_: ft.ControlEvent) -> None:
            selected = [
                permission_id
                for permission_id, box in checkbox_map.items()
                if box.value
            ]
            self.logic.sync_role_permissions(role.id, selected)
            if self.state.error_message:
                error_text.value = self.state.error_message
                dialog.update()
            else:
                self._close_dialog()

        hint = ft.Text(
            "Centang aksi yang boleh diakses role ini. Daftar mengikuti modul "
            "yang terpasang di aplikasi.",
            size=11,
            color=AppColors.TEXT_MUTED,
        )

        dialog = ft.AlertDialog(
            modal=True,
            title=ft.Text(f"Permission untuk Role: {role.name}"),
            content=ft.Column(
                tight=True,
                width=560,
                height=460,
                spacing=10,
                scroll=ft.ScrollMode.AUTO,
                controls=[hint, *sections, error_text],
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

    def _close_dialog(self) -> None:
        self._page.pop_dialog()