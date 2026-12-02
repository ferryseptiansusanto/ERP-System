# ---- file: modules/sales/invoice/invoice_logic.py ----
from __future__ import annotations
from uuid import UUID

import logging
from datetime import date
from decimal import Decimal
from typing import TYPE_CHECKING
from typing import Callable, List, Optional, Tuple

from sqlalchemy import or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from core.access_scope import AccessScope
from core.base_logic import BaseLogic
from core.database import get_db_session
from model.models import (
    CustomerInvoice,
    CustomerInvoiceLine,
    DocumentStatus,
    Partner,
    Product,
)
from modules.consolidation import translation_service
from modules.sales.invoice.invoice_state import InvoiceSnapshot, InvoiceState
from modules.sales.sales_options import CustomerOption, ProductOption
from modules.sales.sales_service import (
    load_customers,
    load_products,
    parse_date,
    parse_decimal,
)

if TYPE_CHECKING:
    from core.permissions import EffectivePermissions

logger = logging.getLogger(__name__)


class InvoiceLogic(BaseLogic):
    """Business logic and data access for the Customer Invoice module."""

    module_id = "sales_invoice"

    def __init__(
        self,
        state: InvoiceState,
        on_change: Callable[[], None],
        scope: Optional[AccessScope] = None,
        permissions: Optional["EffectivePermissions"] = None,
    ) -> None:
        # The scope is resolved from ``context_manager`` lazily by BaseLogic
        # when the shell does not inject one.
        super().__init__(
            state, on_change, permissions=permissions, scope=scope
        )

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------
    def refresh(self) -> None:
        """Load customers, products, and customer invoices."""
        self.state.is_loading = True
        self._notify()
        try:
            with get_db_session() as session:
                self.state.customers = self._load_customers(session)
                self.state.products = self._load_products(session)
                self.state.invoices = self._load_invoices(session)
                self.state.functional_currency = (
                    translation_service.functional_currency(
                        session, self.scope.company_id
                    )
                    or ""
                )
        except Exception:
            logger.exception("Failed to load invoice data")
            self.state.error_message = "Gagal memuat data invoice."
        finally:
            self.state.is_loading = False
        self._notify()

    def set_search(self, query: str) -> None:
        """Update the search filter and reload the list."""
        self.state.search_query = (query or "").strip()
        self.refresh()

    def create_invoice(
        self,
        code: str,
        invoice_date: str,
        due_date: str,
        customer_id: Optional[UUID],
        note: str,
        lines: List[Tuple[Optional[UUID], str, str, str]],
        currency: str = "",
    ) -> None:
        code = code.strip()
        note = note.strip()

        def mutate(session: Session) -> None:
            self._require("create")
            if not code:
                raise ValueError("Nomor dokumen wajib diisi.")
            if not customer_id:
                raise ValueError("Customer wajib dipilih.")
            self.scope.require_branch("membuat invoice")
            if session.get(Partner, customer_id) is None:
                raise ValueError("Customer tidak ditemukan.")
            if session.query(CustomerInvoice).filter(
                CustomerInvoice.code == code
            ).first():
                raise ValueError(f"Nomor dokumen '{code}' sudah digunakan.")

            parsed_date = parse_date(invoice_date)
            parsed_due_date = self._parse_due_date(due_date)
            parsed_lines = self._parse_lines(session, lines)

            # The invoice total is recorded in its own currency and in the
            # entity's functional currency (21-multi-currency.md rule 3).
            stamp = self.scope.stamp()
            total = translation_service.quantize_money(
                sum(
                    (
                        quantity * unit_price
                        for _, _, quantity, unit_price in parsed_lines
                    ),
                    Decimal("0"),
                )
            )
            converted = translation_service.convert_document_total(
                session,
                total,
                currency,
                stamp.get("company_id"),
                parsed_date,
            )

            invoice = CustomerInvoice(
                code=code,
                invoice_date=parsed_date,
                due_date=parsed_due_date,
                customer_id=customer_id,
                note=note or None,
                status=DocumentStatus.DRAFT,
                currency=converted.currency,
                exchange_rate=converted.exchange_rate,
                total_amount=converted.amount,
                amount_in_base_ccy=converted.amount_in_base_ccy,
                **stamp,
            )
            for product_id, description, quantity, unit_price in parsed_lines:
                invoice.lines.append(
                    CustomerInvoiceLine(
                        product_id=product_id,
                        description=description or None,
                        quantity=quantity,
                        unit_price=unit_price,
                    )
                )
            session.add(invoice)

        self._mutate(mutate, f"Invoice '{code}' berhasil dibuat.")

    def delete_invoice(self, invoice_id: UUID) -> None:
        def mutate(session: Session) -> None:
            self._require("delete")
            invoice = self._get_invoice(session, invoice_id)
            session.delete(invoice)

        self._mutate(mutate, "Invoice berhasil dihapus.")

    # ------------------------------------------------------------------
    # Data access helpers
    # ------------------------------------------------------------------
    def _load_invoices(self, session: Session) -> List[InvoiceSnapshot]:
        query = session.query(CustomerInvoice).options(
            joinedload(CustomerInvoice.customer),
            joinedload(CustomerInvoice.lines).joinedload(CustomerInvoiceLine.product),
        )
        query = self.scope.apply(query, CustomerInvoice)
        search = self.state.search_query.strip()
        if search:
            like = f"%{search}%"
            query = query.filter(
                or_(
                    CustomerInvoice.code.ilike(like),
                    CustomerInvoice.note.ilike(like),
                )
            )
        invoices = query.order_by(CustomerInvoice.id.desc()).all()
        return [self._to_snapshot(invoice) for invoice in invoices]

    def _load_customers(self, session: Session) -> List[CustomerOption]:
        return [
            CustomerOption(id=customer.id, code=customer.code, name=customer.name)
            for customer in load_customers(session)
        ]

    def _load_products(self, session: Session) -> List[ProductOption]:
        return [
            ProductOption(id=product.id, sku=product.sku, name=product.name)
            for product in load_products(session)
        ]

    def _get_invoice(self, session: Session, invoice_id: UUID) -> CustomerInvoice:
        invoice = session.get(CustomerInvoice, invoice_id)
        if invoice is None or not self.scope.matches(
            invoice.company_id, invoice.branch_id
        ):
            raise ValueError("Invoice tidak ditemukan pada cabang aktif.")
        return invoice

    def _parse_lines(
        self, session: Session, lines: List[Tuple[Optional[UUID], str, str, str]]
    ) -> List[Tuple[Optional[UUID], str, Decimal, Decimal]]:
        if not lines:
            raise ValueError("Minimal satu baris produk wajib diisi.")
        parsed: List[Tuple[UUID, str, Decimal, Decimal]] = []
        for product_id, description, raw_quantity, raw_price in lines:
            if not product_id:
                raise ValueError("Produk pada baris wajib dipilih.")
            if session.get(Product, product_id) is None:
                raise ValueError("Salah satu produk tidak ditemukan.")
            quantity = parse_decimal(raw_quantity, "Kuantitas")
            unit_price = parse_decimal(raw_price, "Harga satuan")
            if quantity <= 0:
                raise ValueError("Kuantitas harus lebih besar dari nol.")
            parsed.append((product_id, (description or "").strip(), quantity, unit_price))
        return parsed

    @staticmethod
    def _parse_due_date(value: str) -> Optional[date]:
        raw = (value or "").strip()
        if not raw:
            return None
        return parse_date(raw)

    @staticmethod
    def _to_snapshot(invoice: CustomerInvoice) -> InvoiceSnapshot:
        summaries = [
            f"{line.product.name if line.product else '?'} x {line.quantity}"
            for line in invoice.lines
        ]
        return InvoiceSnapshot(
            id=invoice.id,
            code=invoice.code,
            invoice_date=invoice.invoice_date.isoformat()
            if invoice.invoice_date
            else "",
            due_date=invoice.due_date.isoformat() if invoice.due_date else "",
            customer_name=invoice.customer.name if invoice.customer else "-",
            status=invoice.status.value,
            note=invoice.note or "",
            lines_summary=", ".join(summaries),
            total_amount=invoice.total_amount,
            currency=invoice.currency,
            exchange_rate=invoice.exchange_rate,
            amount_in_base_ccy=invoice.amount_in_base_ccy,
        )

    # ------------------------------------------------------------------
    # Mutation wrapper (transaction + messaging)
    # ------------------------------------------------------------------
    def _mutate(
        self, operation: Callable[[Session], None], success_message: str
    ) -> None:
        self.state.error_message = ""
        self.state.success_message = ""
        try:
            # Group mode (consolidation) is read-only: there is no single
            # company/branch to own the write.
            self.require_writable()
            with get_db_session() as session:
                operation(session)
        except ValueError as exc:
            self.state.error_message = str(exc)
            logger.warning("Invoice operation rejected: %s", exc)
        except IntegrityError as exc:
            self.state.error_message = (
                "Data duplikat atau melanggar aturan integritas."
            )
            logger.warning("Invoice operation integrity error: %s", exc)
        except Exception:
            logger.exception("Unexpected error during invoice operation")
            self.state.error_message = "Terjadi kesalahan tak terduga."
        else:
            self.state.success_message = success_message
        self.refresh()

    def _notify(self) -> None:
        if self.on_change:
            self.on_change()
