from __future__ import annotations

from typing import List, Optional

import flet as ft
from core.theme import AppColors

from modules.user_manager.user_logic import UserLogic
from modules.user_manager.user_state import UserItem, UserState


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
    def _on_assign_role(self, user_id: int, value: str) -> None:
        role_id: Optional[int] = int(value) if value else None
        self.logic.assign_role(user_id, role_id)

    def _open_create_dialog(self) -> None:
        username_field = ft.TextField(
            label="Username",
            prefix_icon=ft.Icons.PERSON,
            border=ft.OutlineInputBorder(),
        )
        full_name_field = ft.TextField(
            label="Nama Lengkap", border=ft.OutlineInputBorder()
        )
        email_field = ft.TextField(label="Email", border=ft.OutlineInputBorder())
        password_field = ft.TextField(
            label="Password",
            password=True,
            can_reveal_password=True,
            border=ft.OutlineInputBorder(),
        )
        role_dropdown = ft.Dropdown(
            label="Role", options=self._role_options(), border=ft.OutlineInputBorder()
        )
        active_switch = ft.Switch(label="Aktif", value=True)
        error_text = ft.Text("", color=AppColors.ERROR, size=12)

        def save(_: ft.ControlEvent) -> None:
            self.logic.create_user(
                username=username_field.value or "",
                email=email_field.value or "",
                full_name=full_name_field.value or "",
                password=password_field.value or "",
                role_id=int(role_dropdown.value) if role_dropdown.value else None,
                is_active=active_switch.value,
            )
            if self.state.error_message:
                error_text.value = self.state.error_message
                dialog.update()
            else:
                self._close_dialog()

        dialog = ft.AlertDialog(
            modal=True,
            title=ft.Text("Tambah User"),
            content=ft.Column(
                tight=True,
                width=360,
                spacing=12,
                controls=[
                    username_field,
                    full_name_field,
                    email_field,
                    password_field,
                    role_dropdown,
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

    def _open_edit_dialog(self, user: UserItem) -> None:
        full_name_field = ft.TextField(
            label="Nama Lengkap", value=user.full_name, border=ft.OutlineInputBorder()
        )
        email_field = ft.TextField(
            label="Email", value=user.email, border=ft.OutlineInputBorder()
        )
        role_dropdown = ft.Dropdown(
            label="Role",
            options=self._role_options(),
            value=str(user.role_id) if user.role_id is not None else None,
            border=ft.OutlineInputBorder(),
        )
        active_switch = ft.Switch(label="Aktif", value=user.is_active)
        error_text = ft.Text("", color=AppColors.ERROR, size=12)

        def save(_: ft.ControlEvent) -> None:
            self.logic.update_user(
                user_id=user.id,
                full_name=full_name_field.value or "",
                email=email_field.value or "",
                role_id=int(role_dropdown.value) if role_dropdown.value else None,
                is_active=active_switch.value,
            )
            if self.state.error_message:
                error_text.value = self.state.error_message
                dialog.update()
            else:
                self._close_dialog()

        dialog = ft.AlertDialog(
            modal=True,
            title=ft.Text(f"Ubah User: {user.username}"),
            content=ft.Column(
                tight=True,
                width=360,
                spacing=12,
                controls=[
                    full_name_field,
                    email_field,
                    role_dropdown,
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
