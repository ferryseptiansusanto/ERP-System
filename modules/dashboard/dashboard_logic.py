from __future__ import annotations

import logging
from calendar import monthrange
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from typing import Callable, Dict, List, Optional, Tuple

from sqlalchemy import func
from sqlalchemy.orm import Session, joinedload

from core.access_scope import AccessScope
from core.database import get_db_session
from model.models import (
    CustomerInvoice,
    CustomerInvoiceLine,
    DocumentStatus,
    JournalEntry,
    Partner,
    Product,
    PurchaseOrder,
    PurchaseOrderLine,
    Quotation,
    Role,
    SalesOrder,
    User,
)
from modules.dashboard.dashboard_registry import (
    ACTION_SPECS,
    METRIC_SPECS,
    SECTION_SPECS,
    DashboardProfile,
    resolve_profile,
)
from modules.dashboard.dashboard_state import (
    DashboardAction,
    DashboardMetric,
    DashboardSection,
    DashboardState,
)
from modules.inventory.inventory_service import get_stock_totals
from modules.login.login_state import UserSnapshot

logger = logging.getLogger(__name__)

LOW_STOCK_THRESHOLD = Decimal("5")

# Documents that still need follow-up work.
OPEN_STATUSES = (
    DocumentStatus.DRAFT,
    DocumentStatus.SUBMITTED,
    DocumentStatus.APPROVED,
    DocumentStatus.PARTIAL,
)

STATUS_LABELS: Dict[DocumentStatus, str] = {
    DocumentStatus.DRAFT: "Draft",
    DocumentStatus.SUBMITTED: "Diajukan",
    DocumentStatus.APPROVED: "Disetujui",
    DocumentStatus.PARTIAL: "Sebagian",
    DocumentStatus.DONE: "Selesai",
    DocumentStatus.CANCELLED: "Dibatalkan",
}


@dataclass(frozen=True)
class DashboardContext:
    """Per-render values shared by every metric builder."""

    user: Optional[UserSnapshot]
    profile: DashboardProfile
    today: date
    month_start: date
    month_end: date
    #: Active company/branch scope; every operational query is filtered by it.
    scope: AccessScope


def _scope_query(query, model, ctx: "DashboardContext"):
    """Filter ``query`` by the active location (company/branch)."""
    return ctx.scope.apply(query, model)


MetricBuilder = Callable[[Session, DashboardContext], Tuple[str, str]]
SectionBuilder = Callable[[Session, DashboardContext], List[List[str]]]


# ----------------------------------------------------------------------
# Formatting helpers
# ----------------------------------------------------------------------
def format_number(value: object) -> str:
    """Format an integer-like value with Indonesian thousand separators."""
    return f"{int(value or 0):,}".replace(",", ".")


def format_currency(value: object) -> str:
    """Format a numeric value as Indonesian rupiah."""
    amount = Decimal(str(value or 0))
    return "Rp " + f"{amount:,.0f}".replace(",", ".")


def format_date(value: Optional[date]) -> str:
    """Format a date as dd-mm-yyyy."""
    if value is None:
        return "-"
    return value.strftime("%d-%m-%Y")


def status_label(status: DocumentStatus) -> str:
    """Return the Indonesian label of a document status."""
    return STATUS_LABELS.get(status, str(status))


# ----------------------------------------------------------------------
# Metric builders
# ----------------------------------------------------------------------
def _metric_total_users(session: Session, ctx: DashboardContext) -> Tuple[str, str]:
    total = session.query(func.count(User.id)).scalar() or 0
    active = (
        session.query(func.count(User.id)).filter(User.is_active.is_(True)).scalar()
        or 0
    )
    return format_number(total), f"{format_number(active)} user aktif"


def _metric_total_roles(session: Session, ctx: DashboardContext) -> Tuple[str, str]:
    total = session.query(func.count(Role.id)).scalar() or 0
    active = (
        session.query(func.count(Role.id)).filter(Role.is_active.is_(True)).scalar()
        or 0
    )
    return format_number(total), f"{format_number(active)} role aktif"


def _metric_total_products(session: Session, ctx: DashboardContext) -> Tuple[str, str]:
    total = session.query(func.count(Product.id)).scalar() or 0
    sellable = (
        session.query(func.count(Product.id))
        .filter(Product.is_sellable.is_(True))
        .scalar()
        or 0
    )
    return format_number(total), f"{format_number(sellable)} dapat dijual"


def _metric_total_partners(session: Session, ctx: DashboardContext) -> Tuple[str, str]:
    total = session.query(func.count(Partner.id)).scalar() or 0
    customers = (
        session.query(func.count(Partner.id))
        .filter(Partner.is_customer.is_(True))
        .scalar()
        or 0
    )
    vendors = (
        session.query(func.count(Partner.id))
        .filter(Partner.is_vendor.is_(True))
        .scalar()
        or 0
    )
    return (
        format_number(total),
        f"{format_number(customers)} customer, {format_number(vendors)} vendor",
    )


def _metric_total_journal_entries(
    session: Session, ctx: DashboardContext
) -> Tuple[str, str]:
    total = _scope_query(
        session.query(func.count(JournalEntry.id)), JournalEntry, ctx
    ).scalar() or 0
    posted = (
        _scope_query(session.query(func.count(JournalEntry.id)), JournalEntry, ctx)
        .filter(JournalEntry.status == DocumentStatus.DONE)
        .scalar()
        or 0
    )
    return format_number(total), f"{format_number(posted)} sudah diposting"


def _metric_today_invoices(session: Session, ctx: DashboardContext) -> Tuple[str, str]:
    count = (
        _scope_query(
            session.query(func.count(CustomerInvoice.id)), CustomerInvoice, ctx
        )
        .filter(CustomerInvoice.invoice_date == ctx.today)
        .scalar()
        or 0
    )
    return format_number(count), "diterbitkan hari ini"


def _invoice_line_total(
    session: Session,
    ctx: DashboardContext,
    start: Optional[date] = None,
    end: Optional[date] = None,
) -> Decimal:
    """Sum invoice line amounts, excluding cancelled invoices.

    Passing ``start``/``end`` restricts the range by invoice date.
    """
    query = session.query(
        func.coalesce(
            func.sum(CustomerInvoiceLine.quantity * CustomerInvoiceLine.unit_price),
            0,
        )
    ).join(
        CustomerInvoice,
        CustomerInvoiceLine.customer_invoice_id == CustomerInvoice.id,
    )
    query = _scope_query(query, CustomerInvoice, ctx)
    query = query.filter(CustomerInvoice.status != DocumentStatus.CANCELLED)
    if start is not None:
        query = query.filter(CustomerInvoice.invoice_date >= start)
    if end is not None:
        query = query.filter(CustomerInvoice.invoice_date <= end)
    return Decimal(str(query.scalar() or 0))


def _metric_today_sales_value(
    session: Session, ctx: DashboardContext
) -> Tuple[str, str]:
    value = _invoice_line_total(session, ctx, ctx.today, ctx.today)
    return format_currency(value), "total nilai invoice"


def _metric_month_sales_value(
    session: Session, ctx: DashboardContext
) -> Tuple[str, str]:
    value = _invoice_line_total(session, ctx, ctx.month_start, ctx.month_end)
    return format_currency(value), ctx.month_start.strftime("%B %Y")


def _metric_month_purchase_value(
    session: Session, ctx: DashboardContext
) -> Tuple[str, str]:
    query = session.query(
        func.coalesce(
            func.sum(PurchaseOrderLine.quantity * PurchaseOrderLine.unit_price),
            0,
        )
    ).join(
        PurchaseOrder,
        PurchaseOrderLine.purchase_order_id == PurchaseOrder.id,
    )
    query = _scope_query(query, PurchaseOrder, ctx).filter(
        PurchaseOrder.order_date >= ctx.month_start,
        PurchaseOrder.order_date <= ctx.month_end,
        PurchaseOrder.status != DocumentStatus.CANCELLED,
    )
    return format_currency(query.scalar()), ctx.month_start.strftime("%B %Y")


def _metric_receivable_value(
    session: Session, ctx: DashboardContext
) -> Tuple[str, str]:
    value = _invoice_line_total(session, ctx)
    outstanding = (
        _scope_query(
            session.query(func.count(CustomerInvoice.id)), CustomerInvoice, ctx
        )
        .filter(
            CustomerInvoice.status.in_(
                (
                    DocumentStatus.DRAFT,
                    DocumentStatus.SUBMITTED,
                    DocumentStatus.APPROVED,
                    DocumentStatus.PARTIAL,
                )
            )
        )
        .scalar()
        or 0
    )
    return format_currency(value), f"{format_number(outstanding)} invoice belum selesai"


def _metric_open_quotations(
    session: Session, ctx: DashboardContext
) -> Tuple[str, str]:
    count = (
        _scope_query(session.query(func.count(Quotation.id)), Quotation, ctx)
        .filter(Quotation.status.in_(OPEN_STATUSES))
        .scalar()
        or 0
    )
    return format_number(count), "menunggu tindak lanjut"


def _metric_open_sales_orders(
    session: Session, ctx: DashboardContext
) -> Tuple[str, str]:
    count = (
        _scope_query(session.query(func.count(SalesOrder.id)), SalesOrder, ctx)
        .filter(SalesOrder.status.in_(OPEN_STATUSES))
        .scalar()
        or 0
    )
    return format_number(count), "belum selesai"


def _metric_open_purchase_orders(
    session: Session, ctx: DashboardContext
) -> Tuple[str, str]:
    count = (
        _scope_query(session.query(func.count(PurchaseOrder.id)), PurchaseOrder, ctx)
        .filter(PurchaseOrder.status.in_(OPEN_STATUSES))
        .scalar()
        or 0
    )
    return format_number(count), "belum selesai"


def _metric_low_stock_count(
    session: Session, ctx: DashboardContext
) -> Tuple[str, str]:
    totals = get_stock_totals(session, scope=ctx.scope)
    low = sum(1 for qty in totals.values() if qty < LOW_STOCK_THRESHOLD)
    return (
        format_number(low),
        f"stok di bawah {int(LOW_STOCK_THRESHOLD)} unit",
    )


METRIC_BUILDERS: Dict[str, MetricBuilder] = {
    "total_users": _metric_total_users,
    "total_roles": _metric_total_roles,
    "total_products": _metric_total_products,
    "total_partners": _metric_total_partners,
    "total_journal_entries": _metric_total_journal_entries,
    "today_invoices": _metric_today_invoices,
    "today_sales_value": _metric_today_sales_value,
    "month_sales_value": _metric_month_sales_value,
    "month_purchase_value": _metric_month_purchase_value,
    "receivable_value": _metric_receivable_value,
    "open_quotations": _metric_open_quotations,
    "open_sales_orders": _metric_open_sales_orders,
    "open_purchase_orders": _metric_open_purchase_orders,
    "low_stock_count": _metric_low_stock_count,
}


# ----------------------------------------------------------------------
# Section builders
# ----------------------------------------------------------------------
def _recent_invoice_rows(
    session: Session, ctx: DashboardContext
) -> List[List[str]]:
    query = _scope_query(
        session.query(CustomerInvoice).options(joinedload(CustomerInvoice.customer)),
        CustomerInvoice,
        ctx,
    )
    invoices = query.order_by(
        CustomerInvoice.invoice_date.desc(), CustomerInvoice.id.desc()
    ).limit(5).all()
    return [
        [
            invoice.code,
            format_date(invoice.invoice_date),
            invoice.customer.name if invoice.customer else "-",
            status_label(invoice.status),
        ]
        for invoice in invoices
    ]


def _recent_sales_order_rows(
    session: Session, ctx: DashboardContext
) -> List[List[str]]:
    query = _scope_query(
        session.query(SalesOrder).options(joinedload(SalesOrder.customer)),
        SalesOrder,
        ctx,
    )
    orders = query.order_by(
        SalesOrder.order_date.desc(), SalesOrder.id.desc()
    ).limit(5).all()
    return [
        [
            order.code,
            format_date(order.order_date),
            order.customer.name if order.customer else "-",
            status_label(order.status),
        ]
        for order in orders
    ]


def _recent_purchase_order_rows(
    session: Session, ctx: DashboardContext
) -> List[List[str]]:
    query = _scope_query(
        session.query(PurchaseOrder).options(joinedload(PurchaseOrder.vendor)),
        PurchaseOrder,
        ctx,
    )
    orders = query.order_by(
        PurchaseOrder.order_date.desc(), PurchaseOrder.id.desc()
    ).limit(5).all()
    return [
        [
            order.code,
            format_date(order.order_date),
            order.vendor.name if order.vendor else "-",
            status_label(order.status),
        ]
        for order in orders
    ]


def _recent_journal_rows(
    session: Session, ctx: DashboardContext
) -> List[List[str]]:
    query = _scope_query(session.query(JournalEntry), JournalEntry, ctx)
    entries = query.order_by(
        JournalEntry.entry_date.desc(), JournalEntry.id.desc()
    ).limit(5).all()
    return [
        [
            entry.code,
            format_date(entry.entry_date),
            entry.note or "-",
            status_label(entry.status),
        ]
        for entry in entries
    ]


SECTION_BUILDERS: Dict[str, SectionBuilder] = {
    "recent_invoices": _recent_invoice_rows,
    "recent_sales_orders": _recent_sales_order_rows,
    "recent_purchase_orders": _recent_purchase_order_rows,
    "recent_journals": _recent_journal_rows,
}


# ----------------------------------------------------------------------
# Logic
# ----------------------------------------------------------------------
class DashboardLogic:
    """Resolve the role profile and load its data from the database."""

    def __init__(
        self,
        state: DashboardState,
        user: Optional[UserSnapshot],
        on_change: Optional[Callable[[], None]] = None,
        scope: Optional[AccessScope] = None,
    ) -> None:
        self.state = state
        self.user = user
        self.on_change = on_change
        self._scope = scope

    @property
    def scope(self) -> AccessScope:
        """Company/branch scope of the active context.

        Resolved from :data:`core.context.context_manager` on first use when no
        scope was injected, so the dashboard can never query unrestricted data
        by accident. Raises ``RuntimeError`` while no context is published.
        """
        if self._scope is None:
            from core.context import context_manager

            self._scope = context_manager.get().to_scope()
        return self._scope

    @scope.setter
    def scope(self, value: AccessScope) -> None:
        """Re-point the scope when the user switches location."""
        self._scope = value

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------
    def refresh(self) -> None:
        """Rebuild the dashboard profile and its data."""
        self.state.is_loading = True
        self.state.error_message = ""
        self._notify()

        try:
            with get_db_session() as session:
                role_code, role_name = self._resolve_role(session)
                profile = resolve_profile(role_code)
                context = self._build_context(profile)

                self.state.role_code = profile.code
                self.state.role_name = role_name or profile.code.title()
                self.state.user_name = self._user_display_name()
                self.state.title = profile.title
                self.state.subtitle = profile.subtitle
                self.state.greeting = self._build_greeting()
                self.state.metrics = self._build_metrics(session, profile, context)
                self.state.actions = self._build_actions(profile)
                self.state.sections = self._build_sections(session, profile, context)
        except Exception:
            logger.exception("Failed to load dashboard data")
            self.state.error_message = "Gagal memuat data dashboard."
        finally:
            self.state.is_loading = False
        self._notify()

    # ------------------------------------------------------------------
    # Internals
    # ------------------------------------------------------------------
    def _resolve_role(self, session: Session) -> Tuple[str, str]:
        """Return the (code, name) of the logged-in user's role."""
        if self.user is None:
            return "default", ""

        role_id = getattr(self.user, "role_id", None)
        if role_id is not None:
            role = session.get(Role, role_id)
            if role is not None:
                return (role.code or "").strip().lower(), role.name or ""

        if getattr(self.user, "is_superuser", False):
            return "admin", "Administrator"
        return "default", ""

    def _build_context(self, profile: DashboardProfile) -> DashboardContext:
        today = date.today()
        last_day = monthrange(today.year, today.month)[1]
        return DashboardContext(
            user=self.user,
            profile=profile,
            today=today,
            month_start=today.replace(day=1),
            month_end=today.replace(day=last_day),
            scope=self.scope,
        )

    def _user_display_name(self) -> str:
        if self.user is None:
            return ""
        return (
            getattr(self.user, "full_name", "")
            or getattr(self.user, "username", "")
            or ""
        )

    def _build_greeting(self) -> str:
        hour = datetime.now().hour
        if hour < 11:
            return "Selamat pagi"
        if hour < 15:
            return "Selamat siang"
        if hour < 19:
            return "Selamat sore"
        return "Selamat malam"

    def _build_metrics(
        self,
        session: Session,
        profile: DashboardProfile,
        context: DashboardContext,
    ) -> List[DashboardMetric]:
        metrics: List[DashboardMetric] = []
        for key in profile.metric_keys:
            spec = METRIC_SPECS.get(key)
            builder = METRIC_BUILDERS.get(key)
            if spec is None or builder is None:
                logger.warning("Unknown dashboard metric key: %s", key)
                continue
            value, caption = builder(session, context)
            metrics.append(
                DashboardMetric(
                    key=spec.key,
                    label=spec.label,
                    value=value,
                    caption=caption,
                    icon=spec.icon,
                    tone=spec.tone,
                )
            )
        return metrics

    def _build_actions(self, profile: DashboardProfile) -> List[DashboardAction]:
        actions: List[DashboardAction] = []
        for key in profile.action_keys:
            spec = ACTION_SPECS.get(key)
            if spec is None:
                logger.warning("Unknown dashboard action key: %s", key)
                continue
            actions.append(
                DashboardAction(
                    key=spec.key,
                    label=spec.label,
                    description=spec.description,
                    icon=spec.icon,
                    category_id=spec.category_id,
                    module_id=spec.module_id,
                )
            )
        return actions

    def _build_sections(
        self,
        session: Session,
        profile: DashboardProfile,
        context: DashboardContext,
    ) -> List[DashboardSection]:
        sections: List[DashboardSection] = []
        for key in profile.section_keys:
            spec = SECTION_SPECS.get(key)
            builder = SECTION_BUILDERS.get(key)
            if spec is None or builder is None:
                logger.warning("Unknown dashboard section key: %s", key)
                continue
            sections.append(
                DashboardSection(
                    key=spec.key,
                    title=spec.title,
                    columns=list(spec.columns),
                    rows=builder(session, context),
                    empty_message=spec.empty_message,
                )
            )
        return sections

    def _notify(self) -> None:
        if self.on_change:
            self.on_change()
