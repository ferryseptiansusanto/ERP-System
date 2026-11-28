# ---- file: modules/app_main/app_main_coordinator.py ----
from __future__ import annotations

import asyncio
from typing import Dict, List

import flet as ft

from core.database import warm_up_database

from modules.app_main.app_main_logic import AppMainLogic
from modules.app_main.app_main_state import AppCategory, AppMainState, ModuleSpec
from modules.app_main.app_main_view import AppMainView

# Coordinator classes are cheap to import (module import only). The expensive
# part ? building the Flet view and querying the database ? happens lazily in
# `ModuleSpec.factory`, only when the module is actually opened.
from modules.accounting.coa.coa_coordinator import CoaCoordinator
from modules.accounting.financial_report.financial_report_coordinator import (
    FinancialReportCoordinator,
)
from modules.accounting.general_ledger.general_ledger_coordinator import (
    GeneralLedgerCoordinator,
)
from modules.accounting.journal.journal_coordinator import JournalCoordinator
from modules.inventory.stock_card.stock_card_coordinator import StockCardCoordinator
from modules.inventory.stock_move.stock_move_coordinator import StockMoveCoordinator
from modules.inventory.stock_opname.stock_opname_coordinator import (
    StockOpnameCoordinator,
)
from modules.login.login_coordinator import LoginCoordinator
from modules.master_data.contact.contact_coordinator import ContactCoordinator
from modules.master_data.product.product_coordinator import ProductCoordinator
from modules.master_data.uom.uom_coordinator import UomCoordinator
from modules.master_data.warehouse.warehouse_coordinator import WarehouseCoordinator
from modules.plugin_manager.plugin_coordinator import PluginCoordinator
from modules.purchasing.goods_receipt.goods_receipt_coordinator import (
    GoodsReceiptCoordinator,
)
from modules.purchasing.purchase_order.purchase_order_coordinator import (
    PurchaseOrderCoordinator,
)
from modules.purchasing.purchase_request.purchase_request_coordinator import (
    PurchaseRequestCoordinator,
)
from modules.purchasing.vendor_bill.vendor_bill_coordinator import VendorBillCoordinator
from modules.role_manager.role_coordinator import RoleCoordinator
from modules.sales.delivery_order.delivery_order_coordinator import (
    DeliveryOrderCoordinator,
)
from modules.sales.invoice.invoice_coordinator import InvoiceCoordinator
from modules.sales.quotation.quotation_coordinator import QuotationCoordinator
from modules.sales.sales_order.sales_order_coordinator import SalesOrderCoordinator
from modules.user_manager.user_coordinator import UserCoordinator


class AppMainCoordinator:
    def __init__(self, page: ft.Page) -> None:
        self.page = page

        # 1. Inisialisasi State & Logic
        self.state = AppMainState()
        self.logic = AppMainLogic(state=self.state)

        # Cache: module id -> coordinator instance, dan module id -> view.
        self._module_instances: Dict[str, object] = {}
        self._module_views: Dict[str, ft.Control] = {}
        self._last_viewed_id: str | None = None

        # 2. Bangun navigasi per kategori (metadata saja, tanpa instansiasi)
        self.categories: List[AppCategory] = self._build_categories()
        self.logic.set_categories(self.categories)

        # 3. Inisialisasi View Utama
        self.view = AppMainView(
            page=self.page,
            logic=self.logic,
            view_provider=self._get_module_view,
            categories=self.categories,
        )

        self.logic.on_change = self.view.render

        # 4. Tampilkan kerangka UI lebih dulu (tanpa menyentuh database),
        #    lalu buka koneksi di background agar jendela langsung muncul.
        self.page.add(self.get_view())
        self._schedule_bootstrap()

    # ------------------------------------------------------------------
    # Bootstrap
    # ------------------------------------------------------------------
    def _schedule_bootstrap(self) -> None:
        run_task = getattr(self.page, "run_task", None)
        if callable(run_task):
            try:
                run_task(self._bootstrap)
                return
            except Exception:
                pass
        # Fallback (mis. page tiruan pada pengujian): jalankan langsung.
        warm_up_database()
        self.logic.mark_ready()

    async def _bootstrap(self) -> None:
        """Warm up the DB connection off the UI thread, then load the module."""
        # Koneksi pertama ke server remote bisa memakan waktu beberapa detik.
        # Jalankan di worker thread supaya UI tidak membeku.
        await asyncio.to_thread(warm_up_database)
        self.logic.mark_ready()

    # ------------------------------------------------------------------
    # Category registry
    # ------------------------------------------------------------------
    def _build_categories(self) -> List[AppCategory]:
        """Kelompokkan modul ke dalam kategori navigasi (lazy factories)."""
        return [
            AppCategory(
                id="master_data",
                title="Master Data",
                icon=ft.Icons.DATASET,
                modules=[
                    self._spec(
                        "master_data_contact", "Kontak",
                        ft.Icons.CONTACTS, ContactCoordinator,
                    ),
                    self._spec(
                        "master_data_product", "Product",
                        ft.Icons.INVENTORY_2, ProductCoordinator,
                    ),
                    self._spec(
                        "master_data_uom", "Satuan (UoM)",
                        ft.Icons.STRAIGHTEN, UomCoordinator,
                    ),
                    self._spec(
                        "master_data_warehouse", "Gudang",
                        ft.Icons.WAREHOUSE, WarehouseCoordinator,
                    ),
                ],
            ),
            AppCategory(
                id="inventory",
                title="Inventory",
                icon=ft.Icons.INVENTORY_2,
                modules=[
                    self._spec(
                        "inventory_stock_move", "Mutasi Stok",
                        ft.Icons.SWAP_HORIZ, StockMoveCoordinator,
                    ),
                    self._spec(
                        "inventory_stock_opname", "Stock Opname",
                        ft.Icons.FACT_CHECK, StockOpnameCoordinator,
                    ),
                    self._spec(
                        "inventory_stock_card", "Kartu Stok",
                        ft.Icons.RECEIPT_LONG, StockCardCoordinator,
                    ),
                ],
            ),
            AppCategory(
                id="purchasing",
                title="Purchasing",
                icon=ft.Icons.SHOPPING_CART,
                modules=[
                    self._spec(
                        "purchasing_purchase_request", "Purchase Request",
                        ft.Icons.REQUEST_QUOTE, PurchaseRequestCoordinator,
                    ),
                    self._spec(
                        "purchasing_purchase_order", "Purchase Order",
                        ft.Icons.SHOPPING_CART, PurchaseOrderCoordinator,
                    ),
                    self._spec(
                        "purchasing_goods_receipt", "Goods Receipt",
                        ft.Icons.INVENTORY, GoodsReceiptCoordinator,
                    ),
                    self._spec(
                        "purchasing_vendor_bill", "Vendor Bill",
                        ft.Icons.PAYMENTS, VendorBillCoordinator,
                    ),
                ],
            ),
            AppCategory(
                id="sales",
                title="Sales",
                icon=ft.Icons.POINT_OF_SALE,
                modules=[
                    self._spec(
                        "sales_quotation", "Quotation",
                        ft.Icons.DESCRIPTION, QuotationCoordinator,
                    ),
                    self._spec(
                        "sales_sales_order", "Sales Order",
                        ft.Icons.SHOPPING_CART, SalesOrderCoordinator,
                    ),
                    self._spec(
                        "sales_delivery_order", "Delivery Order",
                        ft.Icons.LOCAL_SHIPPING, DeliveryOrderCoordinator,
                    ),
                    self._spec(
                        "sales_invoice", "Invoice",
                        ft.Icons.RECEIPT_LONG, InvoiceCoordinator,
                    ),
                ],
            ),
            AppCategory(
                id="accounting",
                title="Accounting",
                icon=ft.Icons.ACCOUNT_BALANCE,
                modules=[
                    self._spec(
                        "accounting_coa", "Chart of Accounts",
                        ft.Icons.ACCOUNT_TREE, CoaCoordinator,
                    ),
                    self._spec(
                        "accounting_journal", "Jurnal Umum",
                        ft.Icons.RECEIPT_LONG, JournalCoordinator,
                    ),
                    self._spec(
                        "accounting_general_ledger", "Buku Besar",
                        ft.Icons.ACCOUNT_BALANCE_WALLET, GeneralLedgerCoordinator,
                    ),
                    self._spec(
                        "accounting_financial_report", "Laporan Keuangan",
                        ft.Icons.BAR_CHART, FinancialReportCoordinator,
                    ),
                ],
            ),
            AppCategory(
                id="system",
                title="System",
                icon=ft.Icons.SETTINGS,
                modules=[
                    self._spec(
                        "plugin_manager", "Plugin Manager",
                        ft.Icons.EXTENSION, PluginCoordinator,
                    ),
                    self._spec(
                        "user_manager", "Manajemen User",
                        ft.Icons.PEOPLE, UserCoordinator,
                    ),
                    self._spec(
                        "role_manager", "Role & Permission",
                        ft.Icons.BADGE, RoleCoordinator,
                    ),
                    self._spec(
                        "login", "Login",
                        ft.Icons.LOCK, LoginCoordinator,
                    ),
                ],
            ),
        ]

    def _spec(
        self,
        module_id: str,
        title: str,
        icon: ft.Icons,
        coordinator_cls,
    ) -> ModuleSpec:
        """Create a lazy module spec whose coordinator is built on first open."""
        return ModuleSpec(
            id=module_id,
            title=title,
            icon=icon,
            factory=lambda: coordinator_cls(page=self.page),
        )

    # ------------------------------------------------------------------
    # Lazy module view provider
    # ------------------------------------------------------------------
    def _get_module_view(self, spec: ModuleSpec) -> ft.Control:
        """Return the cached view for a module, building it on first access.

        The view is built exactly once. When a module is re-activated after the
        user navigated away, only its data is refreshed (one query round-trip)
        instead of rebuilding the whole Flet control tree — which used to happen
        on every render, including simple sidebar toggles.
        """
        cached = self._module_views.get(spec.id)

        if cached is None:
            coordinator = self._module_instances.get(spec.id)
            if coordinator is None:
                coordinator = spec.factory()
                self._module_instances[spec.id] = coordinator

            view = coordinator.get_main_view()
            self._module_views[spec.id] = view
            self._last_viewed_id = spec.id
            return view

        if self._last_viewed_id != spec.id:
            coordinator = self._module_instances.get(spec.id)
            refresh = getattr(getattr(coordinator, "logic", None), "refresh", None)
            if callable(refresh):
                refresh()
            self._last_viewed_id = spec.id

        return cached

    def get_view(self) -> ft.Control:
        self.view.render()
        return self.view
