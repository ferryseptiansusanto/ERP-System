# ---- file: modules/app_main/app_main_coordinator.py ----
from __future__ import annotations

import asyncio
import logging
from typing import Dict, List

import flet as ft

from core.database import warm_up_database
from core.module_catalog import MODULE_BY_ID
from model.models import User

from modules.app_main.app_main_logic import AppMainLogic
from modules.app_main.app_main_state import AppCategory, AppMainState, ModuleSpec
from modules.app_main.app_main_view import AppMainView
from modules.app_main.change_password_dialog import ChangePasswordDialog
from modules.app_main.layout import ACTION_CHANGE_PASSWORD, ACTION_LOGOUT
from modules.dashboard.dashboard_coordinator import DashboardCoordinator
from modules.dashboard.dashboard_state import DashboardAction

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

        # Dashboard is rebuilt per authenticated user because its content
        # depends on the user's role.
        self._dashboard_coordinator: DashboardCoordinator | None = None
        self._dashboard_view: ft.Control | None = None

        # 2. Bangun navigasi per kategori (metadata saja, tanpa instansiasi)
        self.categories: List[AppCategory] = self._build_categories()
        self.logic.set_categories(self.categories)
        self._validate_permission_catalog()

        # 3. Login is the application gate: it renders first and keeps every
        #    menu locked until authentication succeeds.
        self.login_coordinator = LoginCoordinator(
            page=self.page,
            on_login_success=self._handle_login_success,
        )

        # 4. Inisialisasi View Utama
        self.view = AppMainView(
            page=self.page,
            logic=self.logic,
            view_provider=self._get_module_view,
            categories=self.categories,
            login_view=self.login_coordinator.get_main_view(),
            dashboard_provider=self._get_dashboard_view,
            on_dashboard_action=self._handle_dashboard_action,
            on_user_menu_action=self._handle_user_menu_action,
            identity_provider=self._current_identity,
        )

        self.logic.on_change = self.view.render

        # 5. Tampilkan kerangka UI lebih dulu (tanpa menyentuh database),
        #    lalu buka koneksi di background agar jendela langsung muncul.
        self.page.add(self.get_view())
        self._schedule_bootstrap()

    # ------------------------------------------------------------------
    # Authentication gate
    # ------------------------------------------------------------------
    def _handle_login_success(self, user: User) -> None:
        """Unlock the navigation and show the dashboard of the user's role."""
        # Drop any dashboard built for a previous session/role.
        self._dashboard_coordinator = None
        self._dashboard_view = None
        self.logic.set_current_user(user)

    # ------------------------------------------------------------------
    # Dashboard
    # ------------------------------------------------------------------
    def _get_dashboard_view(self) -> ft.Control:
        """Build (once per session) and return the role dashboard view."""
        if self._dashboard_view is None:
            self._dashboard_coordinator = DashboardCoordinator(
                page=self.page,
                user=self.logic.state.current_user,
                on_action=self._handle_dashboard_action,
            )
            self._dashboard_view = self._dashboard_coordinator.get_main_view()
        return self._dashboard_view

    def _handle_dashboard_action(self, action: DashboardAction) -> None:
        """Navigate to the module behind a dashboard shortcut."""
        if not self.logic.open_module(action.category_id, action.module_id):
            logging.getLogger(__name__).warning(
                "Dashboard shortcut target not found: %s/%s",
                action.category_id,
                action.module_id,
            )

    # ------------------------------------------------------------------
    # Account menu (top bar chip dropdown)
    # ------------------------------------------------------------------
    def _current_identity(self) -> tuple[str, str]:
        """Return the signed-in user's display name and role name."""
        if self.logic.state.current_user is None:
            # Never leak the previous user's identity once the shell locks.
            return "", ""
        login_state = self.login_coordinator.state
        return (
            login_state.authenticated_user_name,
            login_state.authenticated_role_name,
        )

    def _handle_user_menu_action(self, action: str) -> None:
        if action == ACTION_LOGOUT:
            self._logout()
        elif action == ACTION_CHANGE_PASSWORD:
            self._open_change_password_dialog()

    def _logout(self) -> None:
        """Close the session and drop every cached view of the previous user."""
        self.login_coordinator.logic.handle_logout()

        # Module views may hold data loaded for the previous user.
        self._module_views.clear()
        self._module_instances.clear()
        self._last_viewed_id = None
        self._dashboard_view = None
        self._dashboard_coordinator = None

        self.logic.logout()

    def _open_change_password_dialog(self) -> None:
        if self.logic.state.current_user is None:
            return

        dialog = ChangePasswordDialog(
            page=self.page,
            on_submit=self.login_coordinator.logic.change_password,
            on_success=self._notify_password_changed,
        )
        self.page.show_dialog(dialog)

    def _notify_password_changed(self) -> None:
        self.page.show_dialog(
            ft.SnackBar(content=ft.Text("Password berhasil diubah."))
        )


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
    def _validate_permission_catalog(self) -> None:
        """Warn when navigation modules and the permission catalog drift apart."""
        logger = logging.getLogger(__name__)
        nav_ids = {module.id for category in self.categories for module in category.modules}
        catalog_ids = set(MODULE_BY_ID)

        missing = sorted(nav_ids - catalog_ids)
        if missing:
            logger.warning(
                "Modules without permission catalog entries: %s",
                ", ".join(missing),
            )

        orphan = sorted(catalog_ids - nav_ids)
        if orphan:
            logger.warning(
                "Permission catalog entries without a navigation module: %s",
                ", ".join(orphan),
            )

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
