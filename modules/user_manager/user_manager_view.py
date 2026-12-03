from __future__ import annotations
from uuid import UUID

from dataclasses import dataclass
from typing import Callable, List, Optional

import flet as ft
from core.theme import AppColors

from modules.user_manager.user_manager_logic import UserLogic
from modules.user_manager.user_manager_state import (
    AssignmentData,
    AssignmentInput,
    PermissionOverrideData,
    PermissionOverrideInput,
    UserEditorData,
    UserItem,
    UserState,
)


@dataclass
class _AssignmentEditor:
    company: ft.Dropdown
    all_branches: ft.Checkbox
    branch_list: ft.Column
    branch_checks: dict[UUID, ft.Checkbox]
    role_checks: dict[UUID, ft.Checkbox]
    is_default: ft.Checkbox
    default_branch: ft.Dropdown
    container: ft.Container


@dataclass
class _PermissionOverrideEditor:
    permission: ft.Dropdown
    effect: ft.Dropdown
    container: ft.Control


class UserView(ft.Container):
    def __init__(self, page: ft.Page, state: UserState, logic: UserLogic) -> None:
        super().__init__(expand=True, bgcolor=AppColors.PAGE_BG, padding=20)
        self._page = page
        self.state = state
        self.logic = logic

        self.search_field = ft.TextField(
            label="Cari user...",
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
            heading_text_style=ft.TextStyle(color=AppColors.TABLE_HEADER_TEXT, weight=ft.FontWeight.BOLD, size=12),
            data_text_style=ft.TextStyle(color=AppColors.TABLE_ROW_TEXT, size=12),
            column_spacing=18,
        )

        self.empty_text = ft.Text(
            "Belum ada data user.",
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
                        ft.Icon(ft.Icons.PEOPLE, color=AppColors.PRIMARY, size=24),
                        ft.Text("Manajemen User", size=20, weight=ft.FontWeight.BOLD),
                    ],
                    spacing=10,
                ),
                ft.Row(
                    controls=[
                        self.search_field,
                        ft.Button(
                            content=ft.Text("Tambah User"),
                            icon=ft.Icons.PERSON_ADD,
                            bgcolor=AppColors.PRIMARY,
                            color=AppColors.TEXT_ON_DARK,
                            disabled=not self.logic.can("create"),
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
            ft.DataColumn(ft.Text("Username")),
            ft.DataColumn(ft.Text("Email")),
            ft.DataColumn(ft.Text("Nama Lengkap")),
            ft.DataColumn(ft.Text("Role")),
            ft.DataColumn(ft.Text("Status")),
            ft.DataColumn(ft.Text("Aksi")),
        ]

    def _update_table(self) -> None:
        if not self.state.users:
            self.table_container.content.controls = [self.empty_text]
            return
        self.table.rows = [self._build_row(user) for user in self.state.users]
        self.table_container.content.controls = [self.table]

    def _build_row(self, user: UserItem) -> ft.DataRow:
        return ft.DataRow(
            cells=[
                ft.DataCell(ft.Text(user.username)),
                ft.DataCell(ft.Text(user.email)),
                ft.DataCell(ft.Text(user.full_name)),
                ft.DataCell(self._role_dropdown(user)),
                ft.DataCell(self._status_badge(user.is_active)),
                ft.DataCell(self._action_buttons(user)),
            ]
        )

    def _role_dropdown(self, user: UserItem) -> ft.Dropdown:
        return ft.Dropdown(
            options=self._role_options(),
            value=str(user.role_id) if user.role_id is not None else None,
            width=150,
            dense=True,
            on_select=lambda e, uid=user.id: self._on_assign_role(uid, e.control.value),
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

    def _action_buttons(self, user: UserItem) -> ft.Row:
        return ft.Row(
            spacing=0,
            controls=[
                ft.IconButton(
                    icon=ft.Icons.EDIT,
                    tooltip="Ubah",
                    icon_size=18,
                    on_click=lambda _, u=user: self._open_edit_dialog(u),
                ),
                ft.IconButton(
                    icon=ft.Icons.PASSWORD,
                    tooltip="Ganti Password",
                    icon_size=18,
                    on_click=lambda _, u=user: self._open_password_dialog(u),
                ),
                ft.IconButton(
                    icon=ft.Icons.DELETE,
                    tooltip="Hapus",
                    icon_color=AppColors.DANGER,
                    icon_size=18,
                    on_click=lambda _, u=user: self._confirm_delete(u),
                ),
            ],
        )

    def _role_options(self) -> List[ft.dropdown.Option]:
        return [
            ft.dropdown.Option(key=str(role.id), text=role.name)
            for role in self.state.roles
        ]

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
    # Action handlers
    # ------------------------------------------------------------------
    def _on_assign_role(self, user_id: UUID, value: str) -> None:
        role_id: Optional[UUID] = UUID(value) if value else None
        self.logic.assign_role(user_id, role_id)

    def _open_create_dialog(self) -> None:
        self._open_user_editor()

    def _open_edit_dialog(self, user: UserItem) -> None:
        self._open_user_editor(user)

    def _open_user_editor(self, user: Optional[UserItem] = None) -> None:
        # The logic maps failures to ``state.error_message``; the view only
        # renders, it never writes state nor catches database errors.
        editor_data = self.logic.open_editor(user.id if user else None)
        if editor_data is None:
            return

        username_field = ft.TextField(
            label="Username",
            prefix_icon=ft.Icons.PERSON,
            value=user.username if user else None,
            disabled=user is not None,
            border=ft.OutlineInputBorder(),
        )
        full_name_field = ft.TextField(
            label="Nama Lengkap",
            value=user.full_name if user else None,
            border=ft.OutlineInputBorder(),
        )
        email_field = ft.TextField(
            label="Email",
            value=user.email if user else None,
            border=ft.OutlineInputBorder(),
        )
        password_field = ft.TextField(
            label="Password",
            password=True,
            can_reveal_password=True,
            visible=user is None,
            border=ft.OutlineInputBorder(),
        )
        role_dropdown = ft.Dropdown(
            label="Role",
            options=self._role_options(),
            value=(
                str(user.role_id)
                if user and user.role_id is not None
                else None
            ),
            border=ft.OutlineInputBorder(),
        )
        active_switch = ft.Switch(
            label="Aktif", value=user.is_active if user else True
        )
        error_text = ft.Text("", color=AppColors.ERROR, size=12)
        assignment_panels: List[_AssignmentEditor] = []
        override_panels: List[_PermissionOverrideEditor] = []
        assignment_column = ft.Column(spacing=10)
        override_column = ft.Column(spacing=8)
        dialog: Optional[ft.AlertDialog] = None

        def update_dialog() -> None:
            if dialog is not None:
                try:
                    dialog.update()
                except RuntimeError:
                    pass

        def add_assignment(
            _: Optional[ft.ControlEvent] = None,
            data: Optional[AssignmentData] = None,
        ) -> None:
            panel = self._build_assignment_editor(
                editor_data,
                data,
                on_remove=lambda: remove_assignment(panel),
            )
            assignment_panels.append(panel)
            assignment_column.controls.append(panel.container)
            update_dialog()

        def remove_assignment(panel: _AssignmentEditor) -> None:
            if panel in assignment_panels:
                assignment_panels.remove(panel)
                assignment_column.controls.remove(panel.container)
                update_dialog()

        def add_override(
            _: Optional[ft.ControlEvent] = None,
            data: Optional[PermissionOverrideData] = None,
        ) -> None:
            panel = self._build_override_editor(
                editor_data,
                data,
                on_remove=lambda: remove_override(panel),
            )
            override_panels.append(panel)
            override_column.controls.append(panel.container)
            update_dialog()

        def remove_override(panel: _PermissionOverrideEditor) -> None:
            if panel in override_panels:
                override_panels.remove(panel)
                override_column.controls.remove(panel.container)
                update_dialog()

        for assignment_data in editor_data.assignments:
            add_assignment(data=assignment_data)
        for override_data in editor_data.permission_overrides:
            add_override(data=override_data)

        assignment_section = ft.Column(
            spacing=8,
            controls=[
                ft.Row(
                    alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                    controls=[
                        ft.Text(
                            "Penugasan Perusahaan",
                            size=15,
                            weight=ft.FontWeight.BOLD,
                        ),
                        ft.TextButton(
                            "Tambah Perusahaan",
                            icon=ft.Icons.ADD,
                            on_click=add_assignment,
                        ),
                    ],
                ),
                assignment_column,
                ft.Text(
                    "Pilih satu penugasan default dan cabang default untuk "
                    "konteks awal.",
                    size=11,
                    color=AppColors.TEXT_MUTED,
                ),
            ],
        )
        override_section = ft.Column(
            spacing=8,
            controls=[
                ft.Row(
                    alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                    controls=[
                        ft.Text(
                            "Override Permission Langsung (Opsional)",
                            size=15,
                            weight=ft.FontWeight.BOLD,
                        ),
                        ft.TextButton(
                            "Tambah Override",
                            icon=ft.Icons.ADD,
                            on_click=add_override,
                        ),
                    ],
                ),
                override_column,
                ft.Text(
                    "ALLOW memberi izin langsung; DENY menolak izin langsung.",
                    size=11,
                    color=AppColors.TEXT_MUTED,
                ),
            ],
        )

        def save(_: ft.ControlEvent) -> None:
            try:
                assignments = self._collect_assignments(assignment_panels)
                permission_overrides = self._collect_overrides(override_panels)
                if user is None:
                    self.logic.create_user(
                        username=username_field.value or "",
                        email=email_field.value or "",
                        full_name=full_name_field.value or "",
                        password=password_field.value or "",
                        role_id=(
                            UUID(role_dropdown.value) if role_dropdown.value else None
                        ),
                        is_active=active_switch.value,
                        assignments=assignments,
                        permission_overrides=permission_overrides,
                    )
                else:
                    self.logic.update_user(
                        user_id=user.id,
                        full_name=full_name_field.value or "",
                        email=email_field.value or "",
                        role_id=(
                            UUID(role_dropdown.value) if role_dropdown.value else None
                        ),
                        is_active=active_switch.value,
                        assignments=assignments,
                        permission_overrides=permission_overrides,
                    )
            except ValueError as exc:
                error_text.value = str(exc)
                update_dialog()
                return
            if self.state.error_message:
                error_text.value = self.state.error_message
                update_dialog()
            else:
                self._close_dialog()

        dialog = ft.AlertDialog(
            modal=True,
            title=ft.Text(
                f"Ubah User: {user.username}" if user else "Tambah User"
            ),
            content=ft.Container(
                width=760,
                height=680,
                content=ft.Column(
                    scroll=ft.ScrollMode.AUTO,
                    spacing=12,
                    controls=[
                        username_field,
                        full_name_field,
                        email_field,
                        password_field,
                        role_dropdown,
                        active_switch,
                        ft.Divider(),
                        assignment_section,
                        ft.Divider(),
                        override_section,
                        error_text,
                    ],
                ),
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

    def _build_assignment_editor(
        self,
        data: UserEditorData,
        assignment: Optional[AssignmentData],
        on_remove: Callable[[], None],
    ) -> _AssignmentEditor:
        company = ft.Dropdown(
            label="Perusahaan",
            options=[
                ft.dropdown.Option(key=str(item.id), text=item.name)
                for item in data.companies
            ],
            value=str(assignment.company_id) if assignment else None,
            expand=True,
        )
        all_branches = ft.Checkbox(
            label="Semua cabang",
            value=assignment.is_all_branches if assignment else False,
        )
        branch_list = ft.Column(spacing=2)
        branch_checks: dict[UUID, ft.Checkbox] = {}
        role_checks = {
            role.id: ft.Checkbox(
                label=role.name,
                value=bool(assignment and role.id in assignment.role_ids),
            )
            for role in self.state.roles
        }
        is_default = ft.Checkbox(
            label="Penugasan default",
            value=assignment.is_default if assignment else False,
        )
        default_branch = ft.Dropdown(
            label="Cabang default",
            value=(
                str(assignment.default_branch_id)
                if assignment and assignment.default_branch_id
                else None
            ),
            expand=True,
        )
        panel = _AssignmentEditor(
            company=company,
            all_branches=all_branches,
            branch_list=branch_list,
            branch_checks=branch_checks,
            role_checks=role_checks,
            is_default=is_default,
            default_branch=default_branch,
            container=ft.Container(),
        )

        def refresh_branches(_: Optional[ft.ControlEvent] = None) -> None:
            selected = (
                set(assignment.branch_ids)
                if assignment and company.value == str(assignment.company_id)
                else set()
            )
            branches = [
                branch
                for branch in data.branches
                if str(branch.company_id) == company.value
            ]
            branch_checks.clear()
            branch_list.controls = []
            for branch in branches:
                checkbox = ft.Checkbox(
                    label=branch.name,
                    value=branch.id in selected,
                )
                checkbox.on_change = (
                    lambda _, p=panel: self._refresh_default_branches(p, data)
                )
                branch_checks[branch.id] = checkbox
                branch_list.controls.append(checkbox)
            branch_list.visible = not all_branches.value
            self._refresh_default_branches(panel, data)

        def toggle_all_branches(_: ft.ControlEvent) -> None:
            branch_list.visible = not all_branches.value
            self._refresh_default_branches(panel, data)

        def toggle_default(_: ft.ControlEvent) -> None:
            self._refresh_default_branches(panel, data)

        company.on_select = refresh_branches
        all_branches.on_change = toggle_all_branches
        is_default.on_change = toggle_default

        remove_button = ft.IconButton(
            icon=ft.Icons.DELETE_OUTLINE,
            tooltip="Hapus penugasan",
            icon_color=AppColors.DANGER,
            on_click=lambda _: on_remove(),
        )
        panel.container = ft.Container(
            padding=12,
            border=ft.Border.all(1, AppColors.CARD_BORDER),
            border_radius=6,
            content=ft.Column(
                spacing=6,
                controls=[
                    ft.Row(controls=[company, remove_button]),
                    all_branches,
                    ft.Text("Cabang spesifik", size=12, weight=ft.FontWeight.BOLD),
                    branch_list,
                    ft.Text(
                        "Role untuk perusahaan ini",
                        size=12,
                        weight=ft.FontWeight.BOLD,
                    ),
                    ft.Row(
                        controls=list(role_checks.values()),
                        spacing=8,
                        wrap=True,
                        run_spacing=2,
                    ),
                    is_default,
                    default_branch,
                ],
            ),
        )
        refresh_branches()
        return panel

    def _refresh_default_branches(
        self, panel: _AssignmentEditor, data: UserEditorData
    ) -> None:
        branches = [
            branch for branch in data.branches
            if str(branch.company_id) == panel.company.value
        ]
        if not panel.all_branches.value:
            branches = [
                branch
                for branch in branches
                if branch.id in panel.branch_checks
                and panel.branch_checks[branch.id].value
            ]
        options = [
            ft.dropdown.Option(key=str(branch.id), text=branch.name)
            for branch in branches
        ]
        allowed = {option.key for option in options}
        if panel.default_branch.value not in allowed:
            panel.default_branch.value = None
        panel.default_branch.options = options
        panel.default_branch.disabled = not panel.is_default.value

    def _build_override_editor(
        self,
        data: UserEditorData,
        override: Optional[PermissionOverrideData],
        on_remove: Callable[[], None],
    ) -> _PermissionOverrideEditor:
        permission = ft.Dropdown(
            label="Permission",
            options=[
                ft.dropdown.Option(
                    key=str(item.id),
                    text=f"{item.module_name} · {item.code}",
                )
                for item in data.permissions
            ],
            value=str(override.permission_id) if override else None,
            expand=True,
        )
        effect = ft.Dropdown(
            label="Efek",
            options=[
                ft.dropdown.Option(key="ALLOW", text="ALLOW"),
                ft.dropdown.Option(key="DENY", text="DENY"),
            ],
            value=override.effect if override else None,
            width=140,
        )
        container = ft.Row(
            controls=[
                permission,
                effect,
                ft.IconButton(
                    icon=ft.Icons.DELETE_OUTLINE,
                    tooltip="Hapus override",
                    icon_color=AppColors.DANGER,
                    on_click=lambda _: on_remove(),
                ),
            ]
        )
        return _PermissionOverrideEditor(
            permission=permission,
            effect=effect,
            container=container,
        )

    def _collect_assignments(
        self, panels: List[_AssignmentEditor]
    ) -> List[AssignmentInput]:
        assignments: List[AssignmentInput] = []
        for panel in panels:
            if not panel.company.value:
                raise ValueError("Pilih perusahaan untuk setiap penugasan.")
            if not any(control.value for control in panel.role_checks.values()):
                raise ValueError("Pilih minimal satu role untuk setiap perusahaan.")
            branches = [
                branch_id
                for branch_id, control in panel.branch_checks.items()
                if control.value
            ]
            assignments.append(
                AssignmentInput(
                    company_id=UUID(panel.company.value),
                    is_all_branches=panel.all_branches.value,
                    branch_ids=[] if panel.all_branches.value else branches,
                    role_ids=[
                        role_id
                        for role_id, control in panel.role_checks.items()
                        if control.value
                    ],
                    is_default=panel.is_default.value,
                    default_branch_id=(
                        UUID(panel.default_branch.value)
                        if panel.default_branch.value
                        else None
                    ),
                )
            )
        return assignments

    @staticmethod
    def _collect_overrides(
        panels: List[_PermissionOverrideEditor],
    ) -> List[PermissionOverrideInput]:
        overrides: List[PermissionOverrideInput] = []
        for panel in panels:
            permission_value = panel.permission.value
            effect_value = panel.effect.value
            if not permission_value and not effect_value:
                continue
            if not permission_value or not effect_value:
                raise ValueError("Pilih permission dan efek untuk setiap override.")
            overrides.append(
                PermissionOverrideInput(
                    permission_id=UUID(permission_value),
                    effect=effect_value,
                )
            )
        return overrides

    def _open_password_dialog(self, user: UserItem) -> None:
        password_field = ft.TextField(
            label="Password Baru",
            password=True,
            can_reveal_password=True,
            border=ft.OutlineInputBorder(),
        )
        error_text = ft.Text("", color=AppColors.ERROR, size=12)

        def save(_: ft.ControlEvent) -> None:
            self.logic.change_password(user.id, password_field.value or "")
            if self.state.error_message:
                error_text.value = self.state.error_message
                dialog.update()
            else:
                self._close_dialog()

        dialog = ft.AlertDialog(
            modal=True,
            title=ft.Text(f"Ganti Password: {user.username}"),
            content=ft.Column(
                tight=True,
                width=360,
                spacing=12,
                controls=[password_field, error_text],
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

    def _confirm_delete(self, user: UserItem) -> None:
        def confirm(_: ft.ControlEvent) -> None:
            self.logic.delete_user(user.id)
            self._close_dialog()

        dialog = ft.AlertDialog(
            modal=True,
            title=ft.Text("Konfirmasi Hapus"),
            content=ft.Text(f"Yakin ingin menghapus user '{user.username}'?"),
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
