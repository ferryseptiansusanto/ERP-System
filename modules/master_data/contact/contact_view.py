# ---- file: modules/master_data/contact/contact_view.py ----
from __future__ import annotations

from decimal import Decimal
from typing import List

import flet as ft

from core.theme import AppColors
from modules.master_data.contact.contact_logic import ContactLogic
from modules.master_data.contact.contact_state import ContactSnapshot, ContactState


class ContactView(ft.Container):
    def __init__(
        self, page: ft.Page, state: ContactState, logic: ContactLogic
    ) -> None:
        super().__init__(expand=True, bgcolor=AppColors.PAGE_BG, padding=20)
        self._page = page
        self.state = state
        self.logic = logic

        self.search_field = ft.TextField(
            label="Cari kontak...",
            prefix_icon=ft.Icons.SEARCH,
            border=ft.OutlineInputBorder(),
            width=260,
            on_change=lambda e: self.logic.set_search(e.control.value or ""),
        )

        self.type_filter = ft.Dropdown(
            label="Tipe",
            value="all",
            width=180,
            options=[
                ft.dropdown.Option(key="all", text="Semua"),
                ft.dropdown.Option(key="customer", text="Customer"),
                ft.dropdown.Option(key="vendor", text="Vendor"),
            ],
            border=ft.OutlineInputBorder(),
            on_select=lambda e: self.logic.set_type_filter(e.control.value or "all"),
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
            "Belum ada data kontak.",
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
                        ft.Icon(ft.Icons.CONTACTS, color=AppColors.PRIMARY, size=24),
                        ft.Text(
                            "Kontak (Customer & Vendor)",
                            size=20,
                            weight=ft.FontWeight.BOLD,
                        ),
                    ],
                    spacing=10,
                ),
                ft.Row(
                    controls=[
                        self.search_field,
                        self.type_filter,
                        ft.Button(
                            content=ft.Text("Tambah Kontak"),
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
            ft.DataColumn(ft.Text("Tipe")),
            ft.DataColumn(ft.Text("Email")),
            ft.DataColumn(ft.Text("Telepon")),
            ft.DataColumn(ft.Text("Status")),
            ft.DataColumn(ft.Text("Aksi")),
        ]

    def _update_table(self) -> None:
        if not self.state.contacts:
            self.table_container.content.controls = [self.empty_text]
            return
        self.table.rows = [
            self._build_row(contact) for contact in self.state.contacts
        ]
        self.table_container.content.controls = [self.table]

    def _build_row(self, contact: ContactSnapshot) -> ft.DataRow:
        return ft.DataRow(
            cells=[
                ft.DataCell(ft.Text(contact.code)),
                ft.DataCell(ft.Text(contact.name)),
                ft.DataCell(self._type_badge(contact)),
                ft.DataCell(ft.Text(contact.email or "-")),
                ft.DataCell(ft.Text(contact.phone or "-")),
                ft.DataCell(self._status_badge(contact.is_active)),
                ft.DataCell(self._action_buttons(contact)),
            ]
        )

    def _type_badge(self, contact: ContactSnapshot) -> ft.Control:
        if contact.is_customer and contact.is_vendor:
            label = "Customer & Vendor"
            bgcolor = AppColors.PRIMARY
        elif contact.is_customer:
            label = "Customer"
            bgcolor = AppColors.ACTIVE_BG
        else:
            label = "Vendor"
            bgcolor = ft.Colors.PURPLE

        return ft.Container(
            content=ft.Text(
                label,
                size=11,
                color=AppColors.TEXT_ON_DARK,
            ),
            bgcolor=bgcolor,
            padding=ft.Padding.symmetric(horizontal=8, vertical=3),
            border_radius=10,
            alignment=ft.Alignment.CENTER,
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

    def _action_buttons(self, contact: ContactSnapshot) -> ft.Row:
        return ft.Row(
            spacing=0,
            controls=[
                ft.IconButton(
                    icon=ft.Icons.EDIT,
                    tooltip="Ubah",
                    icon_size=18,
                    on_click=lambda _, c=contact: self._open_edit_dialog(c),
                ),
                ft.IconButton(
                    icon=ft.Icons.DELETE,
                    tooltip="Hapus",
                    icon_color=AppColors.DANGER,
                    icon_size=18,
                    on_click=lambda _, c=contact: self._confirm_delete(c),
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
    # Dialogs
    # ------------------------------------------------------------------
    def _open_create_dialog(self) -> None:
        code_field = ft.TextField(label="Kode", border=ft.OutlineInputBorder())
        name_field = ft.TextField(label="Nama", border=ft.OutlineInputBorder())
        customer_switch = ft.Switch(label="Customer", value=True)
        vendor_switch = ft.Switch(label="Vendor", value=False)
        tax_id_field = ft.TextField(
            label="NPWP", border=ft.OutlineInputBorder()
        )
        email_field = ft.TextField(label="Email", border=ft.OutlineInputBorder())
        phone_field = ft.TextField(label="Telepon", border=ft.OutlineInputBorder())
        address_field = ft.TextField(
            label="Alamat", border=ft.OutlineInputBorder(), multiline=True
        )
        payment_term_field = ft.TextField(
            label="Termin Pembayaran (hari)", value="0", border=ft.OutlineInputBorder()
        )
        credit_limit_field = ft.TextField(
            label="Limit Kredit", value="0", border=ft.OutlineInputBorder()
        )
        active_switch = ft.Switch(label="Aktif", value=True)
        error_text = ft.Text("", color=AppColors.ERROR, size=12)

        def save(_: ft.ControlEvent) -> None:
            self.logic.create_contact(
                code=code_field.value or "",
                name=name_field.value or "",
                is_customer=customer_switch.value,
                is_vendor=vendor_switch.value,
                tax_id=tax_id_field.value or "",
                email=email_field.value or "",
                phone=phone_field.value or "",
                address=address_field.value or "",
                payment_term_days=payment_term_field.value or "",
                credit_limit=credit_limit_field.value or "",
                is_active=active_switch.value,
            )
            if self.state.error_message:
                error_text.value = self.state.error_message
                dialog.update()
            else:
                self._close_dialog()

        dialog = ft.AlertDialog(
            modal=True,
            title=ft.Text("Tambah Kontak"),
            content=ft.Column(
                tight=True,
                width=420,
                spacing=12,
                controls=[
                    code_field,
                    name_field,
                    ft.Row(
                        controls=[customer_switch, vendor_switch],
                        spacing=20,
                    ),
                    tax_id_field,
                    email_field,
                    phone_field,
                    address_field,
                    payment_term_field,
                    credit_limit_field,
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

    def _open_edit_dialog(self, contact: ContactSnapshot) -> None:
        name_field = ft.TextField(
            label="Nama", value=contact.name, border=ft.OutlineInputBorder()
        )
        customer_switch = ft.Switch(label="Customer", value=contact.is_customer)
        vendor_switch = ft.Switch(label="Vendor", value=contact.is_vendor)
        tax_id_field = ft.TextField(
            label="NPWP", value=contact.tax_id, border=ft.OutlineInputBorder()
        )
        email_field = ft.TextField(
            label="Email", value=contact.email, border=ft.OutlineInputBorder()
        )
        phone_field = ft.TextField(
            label="Telepon", value=contact.phone, border=ft.OutlineInputBorder()
        )
        address_field = ft.TextField(
            label="Alamat",
            value=contact.address,
            border=ft.OutlineInputBorder(),
            multiline=True,
        )
        payment_term_field = ft.TextField(
            label="Termin Pembayaran (hari)",
            value=str(contact.payment_term_days),
            border=ft.OutlineInputBorder(),
        )
        credit_limit_field = ft.TextField(
            label="Limit Kredit",
            value=str(contact.credit_limit),
            border=ft.OutlineInputBorder(),
        )
        active_switch = ft.Switch(label="Aktif", value=contact.is_active)
        error_text = ft.Text("", color=AppColors.ERROR, size=12)

        def save(_: ft.ControlEvent) -> None:
            self.logic.update_contact(
                contact_id=contact.id,
                name=name_field.value or "",
                is_customer=customer_switch.value,
                is_vendor=vendor_switch.value,
                tax_id=tax_id_field.value or "",
                email=email_field.value or "",
                phone=phone_field.value or "",
                address=address_field.value or "",
                payment_term_days=payment_term_field.value or "",
                credit_limit=credit_limit_field.value or "",
                is_active=active_switch.value,
            )
            if self.state.error_message:
                error_text.value = self.state.error_message
                dialog.update()
            else:
                self._close_dialog()

        dialog = ft.AlertDialog(
            modal=True,
            title=ft.Text(f"Ubah Kontak: {contact.code}"),
            content=ft.Column(
                tight=True,
                width=420,
                spacing=12,
                controls=[
                    ft.Text(f"Kode: {contact.code}", size=12, color=AppColors.TEXT_MUTED),
                    name_field,
                    ft.Row(
                        controls=[customer_switch, vendor_switch],
                        spacing=20,
                    ),
                    tax_id_field,
                    email_field,
                    phone_field,
                    address_field,
                    payment_term_field,
                    credit_limit_field,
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

    def _confirm_delete(self, contact: ContactSnapshot) -> None:
        def confirm(_: ft.ControlEvent) -> None:
            self.logic.delete_contact(contact.id)
            self._close_dialog()

        dialog = ft.AlertDialog(
            modal=True,
            title=ft.Text("Konfirmasi Hapus"),
            content=ft.Text(f"Yakin ingin menghapus kontak '{contact.name}'?"),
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
