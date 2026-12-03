# ---- file: modules/app_main/app_main_coordinator.py ----
from __future__ import annotations

import asyncio
import logging
from typing import Dict, List

import flet as ft

from core.access_scope import AccessScope
from core.context import AppContext, context_manager
from core.database import get_db_session, warm_up_database
from core.module_catalog import MODULE_BY_ID
from model.models import (
    Role,
    Branch,
    Company,
    UserAssignment,
    UserAssignmentBranch,
    UserAssignmentRole,
    UserBranchAccess,
    UserCompanyAccess,
)
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import joinedload, selectinload

from modules.app_main.app_main_logic import AppMainLogic
from modules.app_main.app_main_state import (
    AppCategory,
    AppMainState,
    LocationOption,
    ModuleSpec,
)
from modules.app_main.app_main_view import AppMainView
from modules.app_main.change_password_dialog import ChangePasswordDialog
from modules.app_main.layout import ACTION_CHANGE_PASSWORD, ACTION_LOGOUT
from modules.dashboard.dashboard_coordinator import DashboardCoordinator
from modules.dashboard.dashboard_state import DashboardAction
from modules.group.group_coordinator import GroupCoordinator
from modules.identity.context_service import (
    activate_context,
    load_saved_context,
    save_context_preference,
)
from modules.identity.identity_service import resolve_permissions
from modules.intercompany.intercompany_coordinator import IntercompanyCoordinator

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
from modules.login.login_state import UserSnapshot
from modules.master_data.company.company_coordinator import CompanyCoordinator
from modules.master_data.contact.contact_coordinator import ContactCoordinator
from modules.master_data.product.product_coordinator import ProductCoordinator
from modules.master_data.uom.uom_coordinator import UomCoordinator
from modules.master_data.warehouse.warehouse_coordinator import WarehouseCoordinator
from modules.plugin_manager.plugin_manager_coordinator import PluginCoordinator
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
from modules.role_manager.role_manager_coordinator import RoleCoordinator
from modules.sales.delivery_order.delivery_order_coordinator import (
    DeliveryOrderCoordinator,
)
from modules.sales.invoice.invoice_coordinator import InvoiceCoordinator
from modules.sales.quotation.quotation_coordinator import QuotationCoordinator
from modules.sales.sales_order.sales_order_coordinator import SalesOrderCoordinator
from modules.user_manager.user_manager_coordinator import UserCoordinator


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
        # Fingerprint of the company/branch structure last used to build the
        # location switcher, so newly created branches show up without relogin.
        self._location_signature: tuple[int, int] | None = None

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
            on_location_change=self._handle_location_change,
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
    def _handle_login_success(self, user: UserSnapshot) -> None:
        """Unlock the navigation and show the dashboard of the user's role."""
        # Drop any dashboard built for a previous session/role.
        self._dashboard_coordinator = None
        self._dashboard_view = None
        try:
            options, default_key = self._load_location_options(user)
            self.state.location_error_message = ""
        except SQLAlchemyError:
            logging.getLogger(__name__).exception(
                "Failed to load user company and branch assignments"
            )
            options, default_key = [], None
            self.state.location_error_message = (
                "Gagal memuat penugasan perusahaan dan cabang."
            )
        # Restore the location this user picked in a previous session when it is
        # still available; otherwise keep the computed default.
        default_key = self._saved_location_key(user, options) or default_key
        self.logic.set_location_options(options, default_key)
        self.logic.set_current_user(user)
        self._location_signature = self._structure_signature()
        self._refresh_permissions()
        # Publish the active context right after login so the dashboard and
        # every module resolve the same company/branch scope.
        self._current_scope(reason="login")

    def _structure_signature(self) -> tuple[int, int]:
        """Cheap fingerprint of the company/branch structure."""
        try:
            with get_db_session() as session:
                return (
                    session.query(Company).count(),
                    session.query(Branch).count(),
                )
        except SQLAlchemyError:
            return (-1, -1)

    def _sync_location_options_if_changed(self) -> None:
        """Reload the switcher when companies or branches were added/removed.

        Options are normally computed once at login. Without this the first
        company a user creates would only appear after signing out and back
        in.
        """
        if self.state.current_user is None:
            return
        signature = self._structure_signature()
        if signature == self._location_signature:
            return
        self._location_signature = signature
        try:
            options, default_key = self._load_location_options(
                self.state.current_user
            )
        except SQLAlchemyError:
            logging.getLogger(__name__).exception(
                "Failed to refresh company and branch assignments"
            )
            return
        # Keep the user's current choice when it is still valid.
        self.logic.set_location_options(
            options, self.state.active_location_key or default_key
        )
        self._refresh_permissions()
        # The fallback may have moved the user to another location, so publish
        # the matching context before any module query runs.
        self._current_scope(reason="location_fallback")

    def _handle_location_change(self, key: str) -> None:
        previous_key = self.state.active_location_key
        if not self.logic.select_location(key) or previous_key == key:
            return
        # Roles are attached per company assignment, so switching location can
        # change the effective permission set.
        self._refresh_permissions()
        scope = self._current_scope(reason="location_change")
        self._save_location_preference()
        for coordinator in self._module_instances.values():
            logic = getattr(coordinator, "logic", None)
            # Cached modules captured the previous scope at construction time;
            # re-point them so their next query is filtered correctly.
            if logic is not None and hasattr(logic, "scope"):
                logic.scope = scope
            # Permission set changes with the company, so re-point it too.
            if logic is not None and hasattr(logic, "permissions"):
                logic.permissions = self.state.permissions
            refresh = getattr(logic, "refresh", None)
            if callable(refresh):
                refresh()
        # The dashboard aggregates company data, so it is rebuilt for the new
        # scope the next time it is shown.
        self._dashboard_view = None
        self._dashboard_coordinator = None
        # Permissions changed with the location, so the sidebar and content
        # must be rebuilt even when no module was opened yet.
        self.logic.notify_change()

    def _refresh_permissions(self) -> None:
        """Resolve permissions for the signed-in user in the active location."""
        user = self.state.current_user
        if user is None:
            self.state.permissions = None
            return
        location = self.state.active_location
        try:
            with get_db_session() as session:
                self.state.permissions = resolve_permissions(
                    session,
                    user.id,
                    company_id=location.company_id if location else None,
                    branch_id=location.branch_id if location else None,
                )
        except SQLAlchemyError:
            logging.getLogger(__name__).exception("Failed to resolve permissions")
            # Deny-by-default on failure instead of leaking access.
            self.state.permissions = None
            self.state.location_error_message = "Gagal memuat izin pengguna."

    def _load_location_options(
        self, user: UserSnapshot
    ) -> tuple[List[LocationOption], str | None]:
        options: List[LocationOption] = []
        default_key: str | None = None
        is_superadmin = user.is_superadmin or user.is_superuser
        with get_db_session() as session:
            # ``user`` is a ``UserSnapshot``: ``role_id`` identifies the role, so
            # the row is re-read here instead of touching a detached ORM entity.
            base_role = (
                session.query(Role)
                .filter(Role.id == user.role_id)
                .first()
                if user.role_id is not None
                else None
            )
            companies = (
                session.query(Company)
                .filter(Company.is_active.is_(True))
                .order_by(Company.name)
                .all()
            )
            company_by_id = {company.id: company for company in companies}
            if is_superadmin:
                assignments = []
                company_ids = list(company_by_id)
                current_assignment_levels: List[int] = []
            else:
                assignments = (
                    session.query(UserAssignment)
                    .options(
                        joinedload(UserAssignment.company),
                        selectinload(UserAssignment.branches).joinedload(
                            UserAssignmentBranch.branch
                        ),
                        selectinload(UserAssignment.roles).joinedload(
                            UserAssignmentRole.role
                        ),
                    )
                    .filter(UserAssignment.user_id == user.id)
                    .all()
                )
                company_ids = []
                for assignment in assignments:
                    if assignment.company_id not in company_by_id:
                        continue
                    if assignment.company_id not in company_ids:
                        company_ids.append(assignment.company_id)

                current_assignment_levels = [
                    link.role.hierarchy_level
                    for assignment in assignments
                    for link in assignment.roles
                    if link.role is not None
                ]
                legacy_company_ids = (
                    [
                        company_id
                        for (company_id,) in session.query(
                            UserCompanyAccess.company_id
                        ).filter(UserCompanyAccess.user_id == user.id)
                    ]
                    if base_role is None or base_role.hierarchy_level <= 2
                    else []
                )
                legacy_branch_ids = [
                    branch_id
                    for (branch_id,) in session.query(UserBranchAccess.branch_id)
                    .filter(UserBranchAccess.user_id == user.id)
                    .all()
                ]
                for company_id in legacy_company_ids:
                    if company_id in company_by_id and company_id not in company_ids:
                        company_ids.append(company_id)
                if legacy_branch_ids:
                    legacy_branch_company_ids = [
                        company_id
                        for (company_id,) in session.query(Branch.company_id).filter(
                            Branch.id.in_(legacy_branch_ids)
                        )
                    ]
                    for company_id in legacy_branch_company_ids:
                        if (
                            company_id in company_by_id
                            and company_id not in company_ids
                        ):
                            company_ids.append(company_id)

            role_levels = current_assignment_levels if not is_superadmin else []
            role_scope_types = [
                link.role.scope_type
                for assignment in assignments
                for link in assignment.roles
                if link.role is not None
            ]
            if base_role is not None:
                role_levels.append(base_role.hierarchy_level)
                role_scope_types.append(base_role.scope_type)
            role_level = min(role_levels, default=4)
            is_holding_admin = is_superadmin or (
                role_level == 1
                and "GLOBAL" in role_scope_types
            )
            if is_holding_admin:
                options.append(
                    LocationOption(
                        key="all-companies",
                        company_id=None,
                        branch_id=None,
                        label="Semua PT (Konsolidasi Grup)",
                        is_consolidated=True,
                    )
                )
                company_ids = list(company_by_id)
            for company_id in company_ids:
                company = company_by_id[company_id]
                matching_assignment = next(
                    (
                        assignment
                        for assignment in assignments
                        if assignment.company_id == company_id
                    ),
                    None,
                )
                company_role_levels = (
                    [
                        link.role.hierarchy_level
                        for link in matching_assignment.roles
                        if link.role is not None
                    ]
                    if matching_assignment is not None
                    else []
                )
                company_role_scopes = (
                    [
                        link.role.scope_type
                        for link in matching_assignment.roles
                        if link.role is not None
                    ]
                    if matching_assignment is not None
                    else []
                )
                if base_role is not None:
                    company_role_levels.append(base_role.hierarchy_level)
                    company_role_scopes.append(base_role.scope_type)
                company_role_level = min(company_role_levels, default=4)
                company_holding_admin = is_holding_admin or (
                    company_role_level == 1 and "GLOBAL" in company_role_scopes
                )
                all_branches = company_holding_admin or (
                    matching_assignment is not None
                    and matching_assignment.is_all_branches
                )
                if company_role_level >= 3 and not company_holding_admin:
                    all_branches = False
                legacy_company_access = (
                    session.query(UserCompanyAccess.id)
                    .filter(
                        UserCompanyAccess.user_id == user.id,
                        UserCompanyAccess.company_id == company_id,
                    )
                    .first()
                    if company_role_level <= 2 or company_holding_admin
                    else None
                )
                if legacy_company_access:
                    all_branches = True

                can_consolidate = company_holding_admin or (
                    company_role_level <= 2 and all_branches
                )

                branches = (
                    session.query(Branch)
                    .filter(
                        Branch.company_id == company_id,
                        Branch.is_active.is_(True),
                    )
                    .order_by(Branch.name)
                    .all()
                )
                if matching_assignment is not None and not all_branches:
                    assigned_ids = {
                        item.branch_id for item in matching_assignment.branches
                    }
                    branches = [
                        branch for branch in branches if branch.id in assigned_ids
                    ]
                if matching_assignment is None and not all_branches:
                    legacy_branch_ids = {
                        branch_id
                        for (branch_id,) in session.query(UserBranchAccess.branch_id)
                        .join(Branch, UserBranchAccess.branch_id == Branch.id)
                        .filter(
                            UserBranchAccess.user_id == user.id,
                            Branch.company_id == company_id,
                        )
                        .all()
                    }
                    branches = [
                        branch for branch in branches if branch.id in legacy_branch_ids
                    ]

                consolidation_key = f"company:{company_id}:all"
                if can_consolidate:
                    options.append(
                        LocationOption(
                            key=consolidation_key,
                            company_id=company_id,
                            branch_id=None,
                            label=f"{company.name} — Semua Cabang",
                            is_consolidated=True,
                        )
                    )
                for branch in branches:
                    key = f"branch:{branch.id}"
                    options.append(
                        LocationOption(
                            key=key,
                            company_id=company_id,
                            branch_id=branch.id,
                            label=f"{company.name} — {branch.name}",
                        )
                    )
                    if (
                        default_key is None
                        and matching_assignment is not None
                        and matching_assignment.is_default
                        and matching_assignment.default_branch_id == branch.id
                    ):
                        default_key = key
                if matching_assignment is not None and matching_assignment.is_default:
                    if (
                        matching_assignment.default_branch_id is None
                        and can_consolidate
                    ):
                        default_key = consolidation_key
                    elif default_key is None and branches:
                        default_key = f"branch:{branches[0].id}"

        # Fallback order: a concrete branch is the safest default because
        # consolidated views cannot create documents. Only fall back to a
        # company-wide or group-wide view when no branch is available.
        if default_key is None:
            branch_options = [o for o in options if o.branch_id is not None]
            company_options = [
                o for o in options if o.branch_id is None and o.company_id is not None
            ]
            if branch_options:
                default_key = branch_options[0].key
            elif company_options:
                default_key = company_options[0].key
            elif options:
                default_key = options[0].key
        return options, default_key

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
                scope=self._current_scope(),
            )
            self._dashboard_view = self._dashboard_coordinator.get_main_view()
        return self._dashboard_view

    def _handle_dashboard_action(self, action: DashboardAction) -> None:
        """Navigate to the module behind a dashboard shortcut."""
        if self.logic.open_module(action.category_id, action.module_id):
            return
        logging.getLogger(__name__).warning(
            "Dashboard shortcut unavailable (missing or not permitted): %s/%s",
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
        context_manager.clear()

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
        nav_ids = {
            module.id
            for category in self.categories
            for module in category.modules
        }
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
                    ModuleSpec(
                        id="master_data_company",
                        title="Perusahaan",
                        icon=ft.Icons.BUSINESS,
                        factory=lambda: CompanyCoordinator(
                            page=self.page,
                            current_user=self.logic.state.current_user,
                            permissions=self.state.permissions,
                        ),
                    ),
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
                id="group",
                title="Group & Consolidation",
                icon=ft.Icons.HUB,
                modules=[
                    self._spec(
                        "group_ownership", "Grup & Kepemilikan",
                        ft.Icons.HUB, GroupCoordinator,
                    ),
                    self._spec(
                        "group_intercompany", "Rekonsiliasi Intercompany",
                        ft.Icons.SWAP_HORIZ, IntercompanyCoordinator,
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
                    ModuleSpec(
                        id="user_manager",
                        title="Manajemen User",
                        icon=ft.Icons.PEOPLE,
                        factory=lambda: UserCoordinator(
                            page=self.page,
                            current_user=self.logic.state.current_user,
                            permissions=self.state.permissions,
                        ),
                    ),
                    ModuleSpec(
                        id="role_manager",
                        title="Role & Permission",
                        icon=ft.Icons.BADGE,
                        factory=lambda: RoleCoordinator(
                            page=self.page,
                            current_user=self.logic.state.current_user,
                            permissions=self.state.permissions,
                        ),
                    ),
                ],
            ),
        ]

    def _current_scope(self, reason: str = "switch") -> AccessScope:
        """Publish the active context and return its data scope.

        ``AppMainState.active_location`` holds the user's selection; the
        canonical context object and its scope resolution live in
        ``core.context``/``core.access_scope`` so logic code never has to
        inspect UI state. Publishing goes through the context service
        (:func:`modules.identity.context_service.activate_context`), which
        records every real location change in ``audit_logs`` (see ``reason``).
        """
        user = self.logic.state.current_user
        context = AppContext.from_location(
            self.state.active_location,
            user_id=user.id if user is not None else None,
            permissions=self.state.permissions,
        )
        activate_context(context, reason=reason)
        # Read the scope back from the manager: modules always receive the
        # published context, never the raw UI selection.
        return context_manager.get().to_scope()

    def _saved_location_key(
        self, user: UserSnapshot, options: List[LocationOption]
    ) -> str | None:
        """Return the key of the location this user selected last session.

        ``user_context_preferences`` stores entity/branch/consolidated flags,
        so the key is matched back against the options the user may still
        access. A stale preference simply falls back to the default location.
        """
        try:
            with get_db_session() as session:
                saved = load_saved_context(session, user.id)
        except SQLAlchemyError:
            logging.getLogger(__name__).exception(
                "Failed to load the saved user context"
            )
            return None
        if saved is None:
            return None
        for option in options:
            if (
                option.company_id == saved.entity_id
                and option.branch_id == saved.branch_id
                and option.is_consolidated == saved.is_consolidated
            ):
                return option.key
        return None

    def _save_location_preference(self) -> None:
        """Persist the active location as the default for the next login."""
        context = context_manager.peek()
        if context is None or context.user_id is None:
            return
        try:
            with get_db_session() as session:
                save_context_preference(session, context)
        except SQLAlchemyError:
            logging.getLogger(__name__).exception(
                "Failed to save the user context preference"
            )

    def _spec(
        self,
        module_id: str,
        title: str,
        icon: ft.Icons,
        coordinator_cls,
    ) -> ModuleSpec:
        """Create a lazy module spec whose coordinator is built on first open.

        Only the keyword arguments the coordinator actually declares are
        passed. Master-data and plugin modules have no concept of a location
        scope, and passing it blindly made those menus crash on open.
        """
        try:
            accepted = set(coordinator_cls.__init__.__code__.co_varnames)
        except AttributeError:  # pragma: no cover - exotic callables
            accepted = {"scope", "permissions"}

        def factory():
            kwargs = {"page": self.page}
            if "scope" in accepted:
                kwargs["scope"] = self._current_scope()
            if "permissions" in accepted:
                kwargs["permissions"] = self.state.permissions
            return coordinator_cls(**kwargs)

        return ModuleSpec(
            id=module_id,
            title=title,
            icon=icon,
            factory=factory,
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
        # Defence in depth: the sidebar hides forbidden modules, but this path
        # is also reached from dashboard shortcuts and cached views.
        if not self.state.can_view_module(spec.id):
            logging.getLogger(__name__).warning(
                "Blocked access to module without permission: %s", spec.id
            )
            return self.view._build_no_access_state()

        self._sync_location_options_if_changed()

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
