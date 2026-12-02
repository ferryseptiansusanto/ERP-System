# ---- file: modules/purchasing/vendor_bill/vendor_bill_logic.py ----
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
    DocumentStatus,
    Partner,
    Product,
    VendorBill,
    VendorBillLine,
)
from modules.consolidation import translation_service
from modules.purchasing.purchasing_options import ProductOption, VendorOption
from modules.purchasing.purchasing_service import (
    load_products,
    load_vendors,
    parse_date,
    parse_decimal,
)
from modules.purchasing.vendor_bill.vendor_bill_state import (
    VendorBillSnapshot,
    VendorBillState,
)

if TYPE_CHECKING:
    from core.permissions import EffectivePermissions

logger = logging.getLogger(__name__)


class VendorBillLogic(BaseLogic):
    """Business logic and data access for the Vendor Bill module."""

    module_id = "purchasing_vendor_bill"

    def __init__(
        self,
        state: VendorBillState,
        on_change: Callable[[], None],
        scope: Optional[AccessScope] = None,
        permissions: Optional["EffectivePermissions"] = None,
    ) -> None:
        super().__init__(
            state, on_change, permissions=permissions, scope=scope
        )

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------
    def refresh(self) -> None:
        """Load vendors, products, and vendor bills."""
        self.state.is_loading = True
        self._notify()
        try:
            with get_db_session() as session:
                self.state.vendors = self._load_vendors(session)
                self.state.products = self._load_products(session)
                self.state.bills = self._load_bills(session)
                self.state.functional_currency = (
                    translation_service.functional_currency(
                        session, self.scope.company_id
                    )
                    or ""
                )
        except Exception:
            logger.exception("Failed to load vendor bill data")
            self.state.error_message = "Gagal memuat data vendor bill."
        finally:
            self.state.is_loading = False
        self._notify()

    def set_search(self, query: str) -> None:
        """Update the search filter and reload the list."""
        self.state.search_query = (query or "").strip()
        self.refresh()

    def create_bill(
        self,
        code: str,
        bill_date: str,
        due_date: str,
        vendor_id: Optional[UUID],
        note: str,
        lines: List[Tuple[Optional[UUID], str, str, str]],
        currency: str = "",
    ) -> None:
        code = code.strip()
        note = note.strip()

        def mutate(session: Session) -> None:
            self._require("create")
            self.scope.require_branch("menyimpan data")
            if not code:
                raise ValueError("Nomor dokumen wajib diisi.")
            if not vendor_id:
                raise ValueError("Vendor wajib dipilih.")
            if session.get(Partner, vendor_id) is None:
                raise ValueError("Vendor tidak ditemukan.")
            if session.query(VendorBill).filter(VendorBill.code == code).first():
                raise ValueError(f"Nomor dokumen '{code}' sudah digunakan.")

            parsed_date = parse_date(bill_date)
            parsed_due_date = self._parse_due_date(due_date)
            parsed_lines = self._parse_lines(session, lines)

            # The bill total is recorded in its own currency and in the entity's
            # functional currency (21-multi-currency.md rule 3).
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

            bill = VendorBill(
                **stamp,
                code=code,
                bill_date=parsed_date,
                due_date=parsed_due_date,
                vendor_id=vendor_id,
                note=note or None,
                status=DocumentStatus.DRAFT,
                currency=converted.currency,
                exchange_rate=converted.exchange_rate,
                total_amount=converted.amount,
                amount_in_base_ccy=converted.amount_in_base_ccy,
            )
            for product_id, description, quantity, unit_price in parsed_lines:
                bill.lines.append(
                    VendorBillLine(
                        product_id=product_id,
                        description=description or None,
                        quantity=quantity,
                        unit_price=unit_price,
                    )
                )
            session.add(bill)

        self._mutate(mutate, f"Vendor bill '{code}' berhasil dibuat.")

    def delete_bill(self, bill_id: UUID) -> None:
        def mutate(session: Session) -> None:
            self._require("delete")
            bill = self._get_bill(session, bill_id)
            session.delete(bill)

        self._mutate(mutate, "Vendor bill berhasil dihapus.")

    # ------------------------------------------------------------------
    # Data access helpers
    # ------------------------------------------------------------------
    def _load_bills(self, session: Session) -> List[VendorBillSnapshot]:
        query = session.query(VendorBill).options(
            joinedload(VendorBill.vendor),
            joinedload(VendorBill.lines).joinedload(VendorBillLine.product),
        )
        search = self.state.search_query.strip()
        if search:
            like = f"%{search}%"
            query = query.filter(
                or_(
                    VendorBill.code.ilike(like),
                    VendorBill.note.ilike(like),
                )
            )
        query = self.scope.apply(query, VendorBill)
        bills = query.order_by(VendorBill.id.desc()).all()
        return [self._to_snapshot(bill) for bill in bills]

    def _load_vendors(self, session: Session) -> List[VendorOption]:
        return [
            VendorOption(id=vendor.id, code=vendor.code, name=vendor.name)
            for vendor in load_vendors(session)
        ]

    def _load_products(self, session: Session) -> List[ProductOption]:
        return [
            ProductOption(id=product.id, sku=product.sku, name=product.name)
            for product in load_products(session)
        ]

    def _get_bill(self, session: Session, bill_id: UUID) -> VendorBill:
        bill = session.get(VendorBill, bill_id)
        if bill is None or not self.scope.matches(
            bill.company_id, bill.branch_id
        ):
            raise ValueError("Vendor bill tidak ditemukan pada cabang aktif.")
        return bill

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
    def _to_snapshot(bill: VendorBill) -> VendorBillSnapshot:
        summaries = [
            f"{line.product.name if line.product else '?'} x {line.quantity}"
            for line in bill.lines
        ]
        return VendorBillSnapshot(
            id=bill.id,
            code=bill.code,
            bill_date=bill.bill_date.isoformat() if bill.bill_date else "",
            due_date=bill.due_date.isoformat() if bill.due_date else "",
            vendor_name=bill.vendor.name if bill.vendor else "-",
            status=bill.status.value,
            note=bill.note or "",
            lines_summary=", ".join(summaries),
            total_amount=bill.total_amount,
            currency=bill.currency,
            exchange_rate=bill.exchange_rate,
            amount_in_base_ccy=bill.amount_in_base_ccy,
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
            logger.warning("Vendor bill operation rejected: %s", exc)
        except IntegrityError as exc:
            self.state.error_message = (
                "Data duplikat atau melanggar aturan integritas."
            )
            logger.warning("Vendor bill operation integrity error: %s", exc)
        except Exception:
            logger.exception("Unexpected error during vendor bill operation")
            self.state.error_message = "Terjadi kesalahan tak terduga."
        else:
            self.state.success_message = success_message
        self.refresh()

    def _notify(self) -> None:
        if self.on_change:
            self.on_change()
