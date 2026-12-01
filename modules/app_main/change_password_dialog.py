from __future__ import annotations

from typing import Callable, Optional

import flet as ft

from core.theme import AppColors


class ChangePasswordDialog(ft.AlertDialog):
    """Self-service password change dialog for the signed-in user.

    ``on_submit`` returns ``None`` when the password was changed, or the
    message to display inline. Validation and database errors therefore arrive
    through the same channel, and the dialog never inspects the logic's state.
    """

    def __init__(
        self,
        page: ft.Page,
        on_submit: Callable[[str, str, str], Optional[str]],
        on_success: Optional[Callable[[], None]] = None,
    ) -> None:
        self._page = page
        self._on_submit = on_submit
        self._on_success = on_success

        self._current_field = self._build_field("Password Saat Ini")
        self._new_field = self._build_field("Password Baru")
        self._confirm_field = self._build_field("Konfirmasi Password Baru")
        self._error_text = ft.Text("", color=AppColors.ERROR, size=12)
        self._error_banner = ft.Container(
            bgcolor=AppColors.ERROR_BG,
            border=ft.Border.all(1, AppColors.ERROR_BORDER),
            border_radius=6,
            padding=10,
            visible=False,
            content=ft.Row(
                spacing=8,
                controls=[
                    ft.Icon(ft.Icons.ERROR_OUTLINE, color=AppColors.ERROR, size=18),
                    self._error_text,
                ],
            ),
        )

        super().__init__(
            modal=True,
            title=ft.Text("Ubah Password", color=AppColors.TEXT_PRIMARY),
            content=ft.Column(
                tight=True,
                width=360,
                spacing=12,
                controls=[
                    ft.Text(
                        "Masukkan password saat ini lalu tentukan password baru "
                        "minimal 8 karakter.",
                        size=12,
                        color=AppColors.TEXT_SECONDARY,
                    ),
                    self._error_banner,
                    self._current_field,
                    self._new_field,
                    self._confirm_field,
                ],
            ),
            actions=[
                ft.TextButton(
                    content=ft.Text("Batal"),
                    on_click=lambda _: self._close(),
                ),
                ft.Button(
                    content=ft.Text("Simpan", weight=ft.FontWeight.BOLD),
                    bgcolor=AppColors.PRIMARY,
                    color=AppColors.TEXT_ON_DARK,
                    on_click=self._submit,
                ),
            ],
        )

    # ------------------------------------------------------------------
    # Builders
    # ------------------------------------------------------------------
    def _build_field(self, label: str) -> ft.TextField:
        return ft.TextField(
            label=label,
            password=True,
            can_reveal_password=True,
            border=ft.OutlineInputBorder(),
            on_submit=self._submit,
        )

    # ------------------------------------------------------------------
    # Events
    # ------------------------------------------------------------------
    def _submit(self, _event: ft.ControlEvent) -> None:
        error = self._on_submit(
            self._current_field.value or "",
            self._new_field.value or "",
            self._confirm_field.value or "",
        )
        if error:
            self._show_error(error)
            return

        self._close()
        if self._on_success:
            self._on_success()

    def _show_error(self, message: str) -> None:
        self._error_text.value = message
        self._error_banner.visible = True
        try:
            self.update()
        except RuntimeError:
            pass

    def _close(self) -> None:
        self._page.pop_dialog()
