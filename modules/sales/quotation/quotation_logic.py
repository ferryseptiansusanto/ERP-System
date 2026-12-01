# ---- file: modules/sales/quotation/quotation_logic.py ----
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
    Quotation,
    QuotationLine,
    Warehouse,
)
from modules.sales.quotation.quotation_state import (
    QuotationSnapshot,
    QuotationState,
)
from modules.sales.sales_options import (
    CustomerOption,
    ProductOption,
    WarehouseOption,
)
from modules.sales.sales_service import (
    load_customers,
    load_products,
    load_warehouses,
    parse_date,
    parse_decimal,
)

if TYPE_CHECKING:
    from core.permissions import EffectivePermissions

logger = logging.getLogger(__name__)


class QuotationLogic(BaseLogic):
    """Business logic and data access for the Quotation module."""

    module_id = "sales_quotation"

    def __init__(
        self,
        state: QuotationState,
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
        """Load customers, products, warehouses, and quotations."""
        self.state.is_loading = True
        self._notify()
        try:
            with get_db_session() as session:
                self.state.customers = self._load_customers(session)
                self.state.products = self._load_products(session)
                self.state.warehouses = self._load_warehouses(session)
                self.state.quotations = self._load_quotations(session)
        except Exception:
            logger.exception("Failed to load quotation data")
            self.state.error_message = "Gagal memuat data quotation."
        finally:
            self.state.is_loading = False
        self._notify()

    def set_search(self, query: str) -> None:
        """Update the search filter and reload the list."""
        self.state.search_query = (query or "").strip()
        self.refresh()

    def create_quotation(
        self,
        code: str,
        quotation_date: str,
        customer_id: Optional[UUID],
        warehouse_id: Optional[UUID],
        valid_until: str,
        note: str,
        lines: List[Tuple[Optional[UUID], str, str]],
    ) -> None:
        code = code.strip()
        note = note.strip()

        def mutate(session: Session) -> None:
            self._require("create")
            self.scope.require_branch("menyimpan data")
            if not code:
                raise ValueError("Nomor dokumen wajib diisi.")
            if not customer_id:
                raise ValueError("Customer wajib dipilih.")
            if session.get(Partner, customer_id) is None:
                raise ValueError("Customer tidak ditemukan.")
            if warehouse_id:
                warehouse = session.get(Warehouse, warehouse_id)
                if warehouse is None or not self.scope.matches_company(
                    warehouse.company_id
                ):
                    raise ValueError(
                        "Gudang tidak ditemukan pada perusahaan aktif."
                    )
            if session.query(Quotation).filter(Quotation.code == code).first():
                raise ValueError(f"Nomor dokumen '{code}' sudah digunakan.")

            parsed_date = parse_date(quotation_date)
            parsed_valid_until = self._parse_valid_until(valid_until)
            parsed_lines = self._parse_lines(session, lines)

            quotation = Quotation(
                **self.scope.stamp(),
                code=code,
                quotation_date=parsed_date,
                customer_id=customer_id,
                warehouse_id=warehouse_id,
                valid_until=parsed_valid_until,
                note=note or None,
                status=DocumentStatus.DRAFT,
            )
            for product_id, quantity, unit_price in parsed_lines:
                quotation.lines.append(
                    QuotationLine(
                        product_id=product_id,
                        quantity=quantity,
                        unit_price=unit_price,
                    )
                )
            session.add(quotation)

        self._mutate(mutate, f"Quotation '{code}' berhasil dibuat.")

    def delete_quotation(self, quotation_id: UUID) -> None:
        def mutate(session: Session) -> None:
            self._require("delete")
            quotation = self._get_quotation(session, quotation_id)
            session.delete(quotation)

        self._mutate(mutate, "Quotation berhasil dihapus.")

    # ------------------------------------------------------------------
    # Data access helpers
    # ------------------------------------------------------------------
    def _load_quotations(self, session: Session) -> List[QuotationSnapshot]:
        query = session.query(Quotation).options(
            joinedload(Quotation.customer),
            joinedload(Quotation.warehouse),
            joinedload(Quotation.lines).joinedload(QuotationLine.product),
        )
        search = self.state.search_query.strip()
        if search:
            like = f"%{search}%"
            query = query.filter(
                or_(
                    Quotation.code.ilike(like),
                    Quotation.note.ilike(like),
                )
            )
        query = self.scope.apply(query, Quotation)
        quotations = query.order_by(Quotation.id.desc()).all()
        return [self._to_snapshot(quotation) for quotation in quotations]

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

    def _load_warehouses(self, session: Session) -> List[WarehouseOption]:
        return [
            WarehouseOption(id=warehouse.id, code=warehouse.code, name=warehouse.name)
            for warehouse in load_warehouses(session, self.scope)
        ]

    def _get_quotation(self, session: Session, quotation_id: UUID) -> Quotation:
        quotation = session.get(Quotation, quotation_id)
        if quotation is None or not self.scope.matches(
            quotation.company_id, quotation.branch_id
        ):
            raise ValueError("Quotation tidak ditemukan pada cabang aktif.")
        return quotation

    def _parse_lines(
        self, session: Session, lines: List[Tuple[Optional[UUID], str, str]]
    ) -> List[Tuple[Optional[UUID], Decimal, Decimal]]:
        if not lines:
            raise ValueError("Minimal satu baris produk wajib diisi.")
        parsed: List[Tuple[UUID, Decimal, Decimal]] = []
        for product_id, raw_quantity, raw_price in lines:
            if not product_id:
                raise ValueError("Produk pada baris wajib dipilih.")
            if session.get(Product, product_id) is None:
                raise ValueError("Salah satu produk tidak ditemukan.")
            quantity = parse_decimal(raw_quantity, "Kuantitas")
            unit_price = parse_decimal(raw_price, "Harga satuan")
            if quantity <= 0:
                raise ValueError("Kuantitas harus lebih besar dari nol.")
            parsed.append((product_id, quantity, unit_price))
        return parsed

    @staticmethod
    def _parse_valid_until(value: str) -> Optional[date]:
        raw = (value or "").strip()
        if not raw:
            return None
        return parse_date(raw)

    @staticmethod
    def _to_snapshot(quotation: Quotation) -> QuotationSnapshot:
        summaries = [
            f"{line.product.name if line.product else '?'} x {line.quantity}"
            for line in quotation.lines
        ]
        total = sum(
            (line.quantity * line.unit_price for line in quotation.lines),
            Decimal("0"),
        )
        return QuotationSnapshot(
            id=quotation.id,
            code=quotation.code,
            quotation_date=quotation.quotation_date.isoformat()
            if quotation.quotation_date
            else "",
            customer_name=quotation.customer.name if quotation.customer else "-",
            warehouse_name=quotation.warehouse.name if quotation.warehouse else "-",
            status=quotation.status.value,
            note=quotation.note or "",
            lines_summary=", ".join(summaries),
            total_amount=total,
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
            logger.warning("Quotation operation rejected: %s", exc)
        except IntegrityError as exc:
            self.state.error_message = (
                "Data duplikat atau melanggar aturan integritas."
            )
            logger.warning("Quotation operation integrity error: %s", exc)
        except Exception:
            logger.exception("Unexpected error during quotation operation")
            self.state.error_message = "Terjadi kesalahan tak terduga."
        else:
            self.state.success_message = success_message
        self.refresh()

    def _notify(self) -> None:
        if self.on_change:
            self.on_change()
