"""Role-based dashboard registry.

Every role code (``roles.code``) maps to a :class:`DashboardProfile` that decides
which KPI cards, quick actions, and table sections are rendered. New roles are
supported without touching the view or the coordinator:

    from modules.dashboard.dashboard_registry import register_profile

    register_profile(DashboardProfile(
        code="gudang",
        title="Dashboard Gudang",
        subtitle="Ringkasan mutasi stok",
        metric_keys=("total_products", "low_stock_count"),
        action_keys=("stock_card",),
    ))

Roles without a registered profile fall back to ``DEFAULT_PROFILE_CODE``.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, Tuple

import flet as ft


@dataclass(frozen=True)
class MetricSpec:
    """Static presentation metadata for a KPI card."""

    key: str
    label: str
    icon: Any
    tone: str = "neutral"


@dataclass(frozen=True)
class ActionSpec:
    """Static metadata for a dashboard shortcut button."""

    key: str
    label: str
    description: str
    icon: Any
    category_id: str
    module_id: str


@dataclass(frozen=True)
class SectionSpec:
    """Static metadata for a recent-documents table."""

    key: str
    title: str
    columns: Tuple[str, ...]
    empty_message: str = "Belum ada data."


@dataclass(frozen=True)
class DashboardProfile:
    """Which dashboard building blocks a role should see."""

    code: str
    title: str
    subtitle: str
    metric_keys: Tuple[str, ...]
    action_keys: Tuple[str, ...] = ()
    section_keys: Tuple[str, ...] = ()


# ----------------------------------------------------------------------
# Building blocks
# ----------------------------------------------------------------------
METRIC_SPECS: Dict[str, MetricSpec] = {
    "total_users": MetricSpec(
        "total_users", "Total User", ft.Icons.PEOPLE, "primary"
    ),
    "total_roles": MetricSpec("total_roles", "Total Role", ft.Icons.BADGE),
    "total_products": MetricSpec(
        "total_products", "Total Produk", ft.Icons.INVENTORY_2
    ),
    "total_partners": MetricSpec(
        "total_partners", "Total Mitra", ft.Icons.CONTACTS
    ),
    "total_journal_entries": MetricSpec(
        "total_journal_entries", "Jurnal", ft.Icons.RECEIPT_LONG, "success"
    ),
    "today_invoices": MetricSpec(
        "today_invoices", "Invoice Hari Ini", ft.Icons.RECEIPT_LONG, "primary"
    ),
    "today_sales_value": MetricSpec(
        "today_sales_value", "Penjualan Hari Ini", ft.Icons.PAYMENTS, "success"
    ),
    "open_quotations": MetricSpec(
        "open_quotations", "Quotation Terbuka", ft.Icons.DESCRIPTION
    ),
    "open_sales_orders": MetricSpec(
        "open_sales_orders", "Sales Order Terbuka", ft.Icons.SHOPPING_CART
    ),
    "open_purchase_orders": MetricSpec(
        "open_purchase_orders", "PO Terbuka", ft.Icons.SHOPPING_CART
    ),
    "month_sales_value": MetricSpec(
        "month_sales_value", "Penjualan Bulan Ini", ft.Icons.TRENDING_UP, "success"
    ),
    "month_purchase_value": MetricSpec(
        "month_purchase_value", "Pembelian Bulan Ini", ft.Icons.SHOPPING_CART
    ),
    "receivable_value": MetricSpec(
        "receivable_value", "Piutang Berjalan", ft.Icons.ACCOUNT_BALANCE_WALLET,
        "warning",
    ),
    "low_stock_count": MetricSpec(
        "low_stock_count", "Stok Menipis", ft.Icons.WARNING_AMBER, "warning"
    ),
}

ACTION_SPECS: Dict[str, ActionSpec] = {
    "product": ActionSpec(
        "product", "Produk", "Kelola master produk dan harga",
        ft.Icons.INVENTORY_2, "master_data", "master_data_product",
    ),
    "contact": ActionSpec(
        "contact", "Kontak", "Kelola customer dan vendor",
        ft.Icons.CONTACTS, "master_data", "master_data_contact",
    ),
    "warehouse": ActionSpec(
        "warehouse", "Gudang", "Kelola daftar gudang",
        ft.Icons.WAREHOUSE, "master_data", "master_data_warehouse",
    ),
    "quotation": ActionSpec(
        "quotation", "Buat Quotation", "Penawaran harga ke customer",
        ft.Icons.DESCRIPTION, "sales", "sales_quotation",
    ),
    "sales_order": ActionSpec(
        "sales_order", "Sales Order", "Pesanan penjualan customer",
        ft.Icons.SHOPPING_CART, "sales", "sales_sales_order",
    ),
    "invoice": ActionSpec(
        "invoice", "Invoice", "Faktur penjualan (piutang)",
        ft.Icons.RECEIPT_LONG, "sales", "sales_invoice",
    ),
    "purchase_order": ActionSpec(
        "purchase_order", "Purchase Order", "Pesanan pembelian ke vendor",
        ft.Icons.REQUEST_QUOTE, "purchasing", "purchasing_purchase_order",
    ),
    "goods_receipt": ActionSpec(
        "goods_receipt", "Goods Receipt", "Penerimaan barang dari vendor",
        ft.Icons.INVENTORY, "purchasing", "purchasing_goods_receipt",
    ),
    "journal": ActionSpec(
        "journal", "Jurnal Umum", "Catat jurnal akuntansi",
        ft.Icons.RECEIPT_LONG, "accounting", "accounting_journal",
    ),
    "financial_report": ActionSpec(
        "financial_report", "Laporan Keuangan", "Laba rugi dan neraca",
        ft.Icons.BAR_CHART, "accounting", "accounting_financial_report",
    ),
    "stock_card": ActionSpec(
        "stock_card", "Kartu Stok", "Riwayat mutasi per produk",
        ft.Icons.RECEIPT_LONG, "inventory", "inventory_stock_card",
    ),
    "user_manager": ActionSpec(
        "user_manager", "Manajemen User", "Tambah dan atur akun pengguna",
        ft.Icons.PEOPLE, "system", "user_manager",
    ),
    "role_manager": ActionSpec(
        "role_manager", "Role & Permission", "Atur hak akses per role",
        ft.Icons.BADGE, "system", "role_manager",
    ),
}

SECTION_SPECS: Dict[str, SectionSpec] = {
    "recent_invoices": SectionSpec(
        "recent_invoices",
        "Invoice Terbaru",
        ("Kode", "Tanggal", "Customer", "Status"),
        "Belum ada invoice.",
    ),
    "recent_sales_orders": SectionSpec(
        "recent_sales_orders",
        "Sales Order Terbaru",
        ("Kode", "Tanggal", "Customer", "Status"),
        "Belum ada sales order.",
    ),
    "recent_purchase_orders": SectionSpec(
        "recent_purchase_orders",
        "Purchase Order Terbaru",
        ("Kode", "Tanggal", "Vendor", "Status"),
        "Belum ada purchase order.",
    ),
    "recent_journals": SectionSpec(
        "recent_journals",
        "Jurnal Terbaru",
        ("Kode", "Tanggal", "Catatan", "Status"),
        "Belum ada jurnal.",
    ),
}

# ----------------------------------------------------------------------
# Role profiles
# ----------------------------------------------------------------------
DEFAULT_PROFILE_CODE = "default"

ADMIN_PROFILE = DashboardProfile(
    code="admin",
    title="Dashboard Administrator",
    subtitle="Ringkasan pengguna, master data, dan aktivitas akuntansi.",
    metric_keys=(
        "total_users",
        "total_roles",
        "total_products",
        "total_journal_entries",
    ),
    action_keys=("user_manager", "role_manager", "journal"),
    section_keys=("recent_journals",),
)

KASIR_PROFILE = DashboardProfile(
    code="kasir",
    title="Dashboard Kasir",
    subtitle="Ringkasan penjualan dan dokumen yang perlu ditindaklanjuti.",
    metric_keys=(
        "today_invoices",
        "today_sales_value",
        "open_quotations",
        "open_sales_orders",
    ),
    action_keys=("quotation", "sales_order", "invoice"),
    section_keys=("recent_invoices",),
)

MANAGER_PROFILE = DashboardProfile(
    code="manager",
    title="Dashboard Manager",
    subtitle="Kinerja penjualan, pembelian, dan kondisi persediaan.",
    metric_keys=(
        "month_sales_value",
        "month_purchase_value",
        "receivable_value",
        "low_stock_count",
    ),
    action_keys=("sales_order", "purchase_order", "financial_report"),
    section_keys=("recent_sales_orders", "recent_purchase_orders"),
)

DEFAULT_PROFILE = DashboardProfile(
    code=DEFAULT_PROFILE_CODE,
    title="Dashboard",
    subtitle="Ringkasan umum data master dan dokumen terbuka.",
    metric_keys=(
        "total_products",
        "total_partners",
        "open_sales_orders",
        "open_purchase_orders",
    ),
    action_keys=("product", "contact"),
)

PROFILES: Dict[str, DashboardProfile] = {
    profile.code: profile
    for profile in (ADMIN_PROFILE, KASIR_PROFILE, MANAGER_PROFILE, DEFAULT_PROFILE)
}


def register_profile(profile: DashboardProfile) -> None:
    """Register (or replace) the dashboard for a role code."""
    PROFILES[profile.code] = profile


def resolve_profile(role_code: str) -> DashboardProfile:
    """Return the profile for a role code, falling back to the default one."""
    key = (role_code or "").strip().lower()
    return PROFILES.get(key, DEFAULT_PROFILE)
