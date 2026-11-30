# ---- file: modules/master_data/product/product_view.py ----
from __future__ import annotations
from uuid import UUID

from decimal import Decimal
from typing import List, Optional

import flet as ft

from core.theme import AppColors
from modules.master_data.product.product_logic import ProductLogic
from modules.master_data.product.product_state import ProductSnapshot, ProductState


class ProductView(ft.Container):
    def __init__(
        self, page: ft.Page, state: ProductState, logic: ProductLogic
    ) -> None:
        super().__init__(expand=True, bgcolor=AppColors.PAGE_BG, padding=20)
        self._page = page
        self.state = state
        self.logic = logic

        self.search_field = ft.TextField(
            label="Cari produk...",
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
            "Belum ada data produk.",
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
                        ft.Icon(ft.Icons.INVENTORY_2, color=AppColors.PRIMARY, size=24),
                        ft.Text("Master Product", size=20, weight=ft.FontWeight.BOLD),
                    ],
                    spacing=10,
                ),
                ft.Row(
                    controls=[
                        self.search_field,
                        ft.Button(
                            content=ft.Text("Tambah Produk"),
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
            ft.DataColumn(ft.Text("SKU")),
            ft.DataColumn(ft.Text("Nama")),
            ft.DataColumn(ft.Text("Kategori")),
            ft.DataColumn(ft.Text("UoM")),
            ft.DataColumn(ft.Text("Harga Jual")),
            ft.DataColumn(ft.Text("Status")),
            ft.DataColumn(ft.Text("Aksi")),
        ]

    def _update_table(self) -> None:
        if not self.state.products:
            self.table_container.content.controls = [self.empty_text]
            return
        self.table.rows = [self._build_row(product) for product in self.state.products]
        self.table_container.content.controls = [self.table]

    def _build_row(self, product: ProductSnapshot) -> ft.DataRow:
        return ft.DataRow(
            cells=[
                ft.DataCell(ft.Text(product.sku)),
                ft.DataCell(ft.Text(product.name)),
                ft.DataCell(ft.Text(product.category_name)),
                ft.DataCell(ft.Text(product.uom_name)),
                ft.DataCell(ft.Text(self._format_price(product.sale_price))),
                ft.DataCell(self._status_badge(product.is_active)),
                ft.DataCell(self._action_buttons(product)),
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

    def _action_buttons(self, product: ProductSnapshot) -> ft.Row:
        return ft.Row(
            spacing=0,
            controls=[
                ft.IconButton(
                    icon=ft.Icons.EDIT,
                    tooltip="Ubah",
                    icon_size=18,
                    on_click=lambda _, p=product: self._open_edit_dialog(p),
                ),
                ft.IconButton(
                    icon=ft.Icons.DELETE,
                    tooltip="Hapus",
                    icon_color=AppColors.DANGER,
                    icon_size=18,
                    on_click=lambda _, p=product: self._confirm_delete(p),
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
    # Option helpers
    # ------------------------------------------------------------------
    def _category_options(self) -> List[ft.dropdown.Option]:
        options = [ft.dropdown.Option(key="", text="— Tanpa Kategori —")]
        options.extend(
            ft.dropdown.Option(
                key=str(category.id), text=f"{category.code} - {category.name}"
            )
            for category in self.state.categories
        )
        return options

    def _uom_options(self) -> List[ft.dropdown.Option]:
        options = [ft.dropdown.Option(key="", text="— Tanpa UoM —")]
        options.extend(
            ft.dropdown.Option(key=str(uom.id), text=f"{uom.code} - {uom.name}")
            for uom in self.state.uoms
        )
        return options

    @staticmethod
    def _parse_optional_id(value: Optional[str]) -> Optional[UUID]:
        return UUID(value) if value else None

    @staticmethod
    def _format_price(value: Decimal) -> str:
        return f"{value:,.2f}"

    # ------------------------------------------------------------------
    # Dialogs
    # ------------------------------------------------------------------
    def _open_create_dialog(self) -> None:
        sku_field = ft.TextField(label="SKU", border=ft.OutlineInputBorder())
        name_field = ft.TextField(label="Nama", border=ft.OutlineInputBorder())
        description_field = ft.TextField(
            label="Deskripsi", border=ft.OutlineInputBorder(), multiline=True
        )
        category_dropdown = ft.Dropdown(
            label="Kategori",
            options=self._category_options(),
            border=ft.OutlineInputBorder(),
        )
        uom_dropdown = ft.Dropdown(
            label="UoM",
            options=self._uom_options(),
            border=ft.OutlineInputBorder(),
        )
        sellable_switch = ft.Switch(label="Dapat dijual", value=True)
        purchasable_switch = ft.Switch(label="Dapat dibeli", value=True)
        cost_field = ft.TextField(
            label="Harga Pokok", value="0", border=ft.OutlineInputBorder()
        )
        price_field = ft.TextField(
            label="Harga Jual", value="0", border=ft.OutlineInputBorder()
        )
        active_switch = ft.Switch(label="Aktif", value=True)
        error_text = ft.Text("", color=AppColors.ERROR, size=12)

        def save(_: ft.ControlEvent) -> None:
            self.logic.create_product(
                sku=sku_field.value or "",
                name=name_field.value or "",
                description=description_field.value or "",
                category_id=self._parse_optional_id(category_dropdown.value),
                uom_id=self._parse_optional_id(uom_dropdown.value),
                is_sellable=sellable_switch.value,
                is_purchasable=purchasable_switch.value,
                standard_cost=cost_field.value or "",
                sale_price=price_field.value or "",
                is_active=active_switch.value,
            )
            if self.state.error_message:
                error_text.value = self.state.error_message
                dialog.update()
            else:
                self._close_dialog()

        dialog = ft.AlertDialog(
            modal=True,
            title=ft.Text("Tambah Produk"),
            content=ft.Column(
                tight=True,
                width=400,
                spacing=12,
                controls=[
                    sku_field,
                    name_field,
                    description_field,
                    category_dropdown,
                    uom_dropdown,
                    sellable_switch,
                    purchasable_switch,
                    cost_field,
                    price_field,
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

    def _open_edit_dialog(self, product: ProductSnapshot) -> None:
        name_field = ft.TextField(
            label="Nama", value=product.name, border=ft.OutlineInputBorder()
        )
        description_field = ft.TextField(
            label="Deskripsi",
            value=product.description,
            border=ft.OutlineInputBorder(),
            multiline=True,
        )
        category_dropdown = ft.Dropdown(
            label="Kategori",
            options=self._category_options(),
            value=str(product.category_id) if product.category_id is not None else "",
            border=ft.OutlineInputBorder(),
        )
        uom_dropdown = ft.Dropdown(
            label="UoM",
            options=self._uom_options(),
            value=str(product.uom_id) if product.uom_id is not None else "",
            border=ft.OutlineInputBorder(),
        )
        sellable_switch = ft.Switch(label="Dapat dijual", value=product.is_sellable)
        purchasable_switch = ft.Switch(
            label="Dapat dibeli", value=product.is_purchasable
        )
        cost_field = ft.TextField(
            label="Harga Pokok",
            value=str(product.standard_cost),
            border=ft.OutlineInputBorder(),
        )
        price_field = ft.TextField(
            label="Harga Jual",
            value=str(product.sale_price),
            border=ft.OutlineInputBorder(),
        )
        active_switch = ft.Switch(label="Aktif", value=product.is_active)
        error_text = ft.Text("", color=AppColors.ERROR, size=12)

        def save(_: ft.ControlEvent) -> None:
            self.logic.update_product(
                product_id=product.id,
                name=name_field.value or "",
                description=description_field.value or "",
                category_id=self._parse_optional_id(category_dropdown.value),
                uom_id=self._parse_optional_id(uom_dropdown.value),
                is_sellable=sellable_switch.value,
                is_purchasable=purchasable_switch.value,
                standard_cost=cost_field.value or "",
                sale_price=price_field.value or "",
                is_active=active_switch.value,
            )
            if self.state.error_message:
                error_text.value = self.state.error_message
                dialog.update()
            else:
                self._close_dialog()

        dialog = ft.AlertDialog(
            modal=True,
            title=ft.Text(f"Ubah Produk: {product.sku}"),
            content=ft.Column(
                tight=True,
                width=400,
                spacing=12,
                controls=[
                    ft.Text(f"SKU: {product.sku}", size=12, color=AppColors.TEXT_MUTED),
                    name_field,
                    description_field,
                    category_dropdown,
                    uom_dropdown,
                    sellable_switch,
                    purchasable_switch,
                    cost_field,
                    price_field,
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

    def _confirm_delete(self, product: ProductSnapshot) -> None:
        def confirm(_: ft.ControlEvent) -> None:
            self.logic.delete_product(product.id)
            self._close_dialog()

        dialog = ft.AlertDialog(
            modal=True,
            title=ft.Text("Konfirmasi Hapus"),
            content=ft.Text(f"Yakin ingin menghapus produk '{product.name}'?"),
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
