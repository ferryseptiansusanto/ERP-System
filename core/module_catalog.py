"""Canonical catalog of modules and their permission actions.

Permissions are **not** free text: every module installed in the application
owns a fixed set of actions (view/create/update/delete). This module is the
single source of truth used by:

* ``modules/role_manager`` to render and assign the permission matrix, and
* ``core/seed.py`` to keep the ``permissions`` table in sync with the catalog.

Adding a new module (or a new plugin) only requires a new
:class:`ModulePermissionSpec` entry — the UI and the seeding logic pick it up
automatically.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, List, Optional, Sequence, Tuple


@dataclass(frozen=True)
class PermissionActionSpec:
    """One action a module can allow (e.g. ``view``)."""

    key: str
    label: str
    description: str


ACTIONS: Tuple[PermissionActionSpec, ...] = (
    PermissionActionSpec("view", "Lihat", "Melihat daftar dan detail data"),
    PermissionActionSpec("create", "Tambah", "Menambahkan data baru"),
    PermissionActionSpec("update", "Ubah", "Mengubah data yang sudah ada"),
    PermissionActionSpec("delete", "Hapus", "Menghapus data"),
)

ACTION_BY_KEY = {action.key: action for action in ACTIONS}

# Default action set for a CRUD module.
FULL_ACTIONS: Tuple[str, ...] = tuple(action.key for action in ACTIONS)
# Read-only modules (reports, ledgers) expose just the view action.
READ_ONLY_ACTIONS: Tuple[str, ...] = ("view",)


@dataclass(frozen=True)
class ModulePermissionSpec:
    """A module together with the actions it exposes."""

    module_id: str
    title: str
    category_id: str
    category_title: str
    plugin: str = "core"
    actions: Tuple[str, ...] = FULL_ACTIONS


@dataclass(frozen=True)
class PermissionDefinition:
    """A concrete permission row derived from the catalog."""

    code: str
    module_id: str
    module_title: str
    category_id: str
    category_title: str
    action: str
    description: str


MODULES: Tuple[ModulePermissionSpec, ...] = (
    # Master Data
    ModulePermissionSpec(
        "master_data_company", "Perusahaan", "master_data", "Master Data",
        plugin="master_data",
    ),
    ModulePermissionSpec(
        "master_data_contact", "Kontak", "master_data", "Master Data",
        plugin="master_data",
    ),
    ModulePermissionSpec(
        "master_data_product", "Product", "master_data", "Master Data",
        plugin="master_data",
    ),
    ModulePermissionSpec(
        "master_data_uom", "Satuan (UoM)", "master_data", "Master Data",
        plugin="master_data",
    ),
    ModulePermissionSpec(
        "master_data_warehouse", "Gudang", "master_data", "Master Data",
        plugin="master_data",
    ),
    # Inventory
    ModulePermissionSpec(
        "inventory_stock_move", "Mutasi Stok", "inventory", "Inventory",
        plugin="inventory",
    ),
    ModulePermissionSpec(
        "inventory_stock_opname", "Stock Opname", "inventory", "Inventory",
        plugin="inventory",
    ),
    ModulePermissionSpec(
        "inventory_stock_card", "Kartu Stok", "inventory", "Inventory",
        plugin="inventory", actions=READ_ONLY_ACTIONS,
    ),
    # Purchasing
    ModulePermissionSpec(
        "purchasing_purchase_request", "Purchase Request", "purchasing",
        "Purchasing", plugin="purchasing",
    ),
    ModulePermissionSpec(
        "purchasing_purchase_order", "Purchase Order", "purchasing",
        "Purchasing", plugin="purchasing",
    ),
    ModulePermissionSpec(
        "purchasing_goods_receipt", "Goods Receipt", "purchasing",
        "Purchasing", plugin="purchasing",
    ),
    ModulePermissionSpec(
        "purchasing_vendor_bill", "Vendor Bill", "purchasing", "Purchasing",
        plugin="purchasing",
    ),
    # Sales
    ModulePermissionSpec(
        "sales_quotation", "Quotation", "sales", "Sales", plugin="sales"
    ),
    ModulePermissionSpec(
        "sales_sales_order", "Sales Order", "sales", "Sales", plugin="sales"
    ),
    ModulePermissionSpec(
        "sales_delivery_order", "Delivery Order", "sales", "Sales",
        plugin="sales",
    ),
    ModulePermissionSpec(
        "sales_invoice", "Invoice", "sales", "Sales", plugin="sales"
    ),
    # Accounting
    ModulePermissionSpec(
        "accounting_coa", "Chart of Accounts", "accounting", "Accounting",
        plugin="accounting",
    ),
    ModulePermissionSpec(
        "accounting_journal", "Jurnal Umum", "accounting", "Accounting",
        plugin="accounting",
    ),
    ModulePermissionSpec(
        "accounting_general_ledger", "Buku Besar", "accounting", "Accounting",
        plugin="accounting", actions=READ_ONLY_ACTIONS,
    ),
    ModulePermissionSpec(
        "accounting_financial_report", "Laporan Keuangan", "accounting",
        "Accounting", plugin="accounting", actions=READ_ONLY_ACTIONS,
    ),
    # Group & Consolidation
    ModulePermissionSpec(
        "group_ownership",
        "Grup & Kepemilikan",
        "group",
        "Group & Consolidation",
    ),
    ModulePermissionSpec(
        "group_intercompany",
        "Rekonsiliasi Intercompany",
        "group",
        "Group & Consolidation",
    ),
    # System
    ModulePermissionSpec(
        "plugin_manager", "Plugin Manager", "system", "System",
        # The plugin catalogue is still in memory: the UI can list plugins
        # (view) and toggle them (update), so only those two actions apply.
        actions=("view", "update"),
    ),
    ModulePermissionSpec(
        "user_manager", "Manajemen User", "system", "System"
    ),
    ModulePermissionSpec(
        "role_manager", "Role & Permission", "system", "System"
    ),
)

MODULE_BY_ID = {module.module_id: module for module in MODULES}

# Permission codes that exist in older databases but are no longer part of the
# catalog are ignored (never deleted) by the seeding step.
CATALOG_CODES = frozenset(
    f"{module.module_id}.{action}"
    for module in MODULES
    for action in module.actions
)


def build_code(module_id: str, action: str) -> str:
    """Return the canonical permission code, e.g. ``sales_invoice.view``."""
    return f"{module_id}.{action}"


def split_code(code: str) -> Tuple[str, str]:
    """Split a permission code into ``(module_id, action)``."""
    module_id, _, action = (code or "").partition(".")
    return module_id, action


def installed_modules(
    installed_plugins: Optional[Iterable[str]] = None,
) -> List[ModulePermissionSpec]:
    """Return catalog modules, optionally limited to installed plugins.

    ``None`` (the default) returns every module registered in the application.
    Pass the ids of the installed plugins to hide modules whose plugin is not
    installed; core modules are always included.
    """
    if installed_plugins is None:
        return list(MODULES)

    installed = {plugin.lower() for plugin in installed_plugins}
    return [
        module
        for module in MODULES
        if module.plugin == "core" or module.plugin.lower() in installed
    ]


def permission_definitions(
    installed_plugins: Optional[Iterable[str]] = None,
) -> List[PermissionDefinition]:
    """Expand the catalog into one definition per module/action pair."""
    definitions: List[PermissionDefinition] = []
    for module in installed_modules(installed_plugins):
        for action_key in module.actions:
            action = ACTION_BY_KEY[action_key]
            definitions.append(
                PermissionDefinition(
                    code=build_code(module.module_id, action_key),
                    module_id=module.module_id,
                    module_title=module.title,
                    category_id=module.category_id,
                    category_title=module.category_title,
                    action=action_key,
                    description=(
                        f"{action.label} data pada modul {module.title}"
                    ),
                )
            )
    return definitions


def actions_for(module_id: str) -> Sequence[PermissionActionSpec]:
    """Return the actions exposed by a module (empty when unknown)."""
    module = MODULE_BY_ID.get(module_id)
    if module is None:
        return ()
    return [ACTION_BY_KEY[key] for key in module.actions]
