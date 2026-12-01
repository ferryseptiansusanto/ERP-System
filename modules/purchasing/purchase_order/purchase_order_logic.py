# ---- file: modules/purchasing/purchase_order/purchase_order_logic.py ----
from __future__ import annotations
from uuid import UUID

import logging
from decimal import Decimal
from typing import TYPE_CHECKING
from typing import Callable, List, Tuple, Optional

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
    PurchaseOrder,
    PurchaseOrderLine,
    Warehouse,
)
from modules.purchasing.purchasing_options import (
    ProductOption,
    VendorOption,
    WarehouseOption,
)
from modules.purchasing.purchasing_service import (
    load_products,
    load_vendors,
    load_warehouses,
    parse_date,
    parse_decimal,
)
from modules.purchasing.purchase_order.purchase_order_state import (
    PurchaseOrderSnapshot,
    PurchaseOrderState,
)

if TYPE_CHECKING:
    from core.permissions import EffectivePermissions

logger = logging.getLogger(__name__)


class PurchaseOrderLogic(BaseLogic):
    """Business logic and data access for the Purchase Order module."""

    module_id = "purchasing_purchase_order"

    def __init__(
        self,
        state: PurchaseOrderState,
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
        """Load vendors, products, warehouses, and purchase orders."""
        self.state.is_loading = True
        self._notify()
        try:
            with get_db_session() as session:
                self.state.vendors = self._load_vendors(session)
                self.state.products = self._load_products(session)
                self.state.warehouses = self._load_warehouses(session)
                self.state.orders = self._load_orders(session)
        except Exception:
            logger.exception("Failed to load purchase order data")
            self.state.error_message = "Gagal memuat data purchase order."
        finally:
            self.state.is_loading = False
        self._notify()

    def set_search(self, query: str) -> None:
        """Update the search filter and reload the list."""
        self.state.search_query = (query or "").strip()
        self.refresh()

    def create_order(
        self,
        code: str,
        order_date: str,
        vendor_id: Optional[UUID],
        warehouse_id: Optional[UUID],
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
            if not vendor_id:
                raise ValueError("Vendor wajib dipilih.")
            if not warehouse_id:
                raise ValueError("Gudang wajib dipilih.")
            if session.get(Partner, vendor_id) is None:
                raise ValueError("Vendor tidak ditemukan.")
            warehouse = session.get(Warehouse, warehouse_id)
            if warehouse is None or not self.scope.matches_company(
                warehouse.company_id
            ):
                raise ValueError("Gudang tidak ditemukan pada perusahaan aktif.")
            if session.query(PurchaseOrder).filter(PurchaseOrder.code == code).first():
                raise ValueError(f"Nomor dokumen '{code}' sudah digunakan.")

            parsed_date = parse_date(order_date)
            parsed_lines = self._parse_lines(session, lines)

            order = PurchaseOrder(
                **self.scope.stamp(),
                code=code,
                order_date=parsed_date,
                vendor_id=vendor_id,
                warehouse_id=warehouse_id,
                note=note or None,
                status=DocumentStatus.DRAFT,
            )
            for product_id, quantity, unit_price in parsed_lines:
                order.lines.append(
                    PurchaseOrderLine(
                        product_id=product_id,
                        quantity=quantity,
                        unit_price=unit_price,
                    )
                )
            session.add(order)

        self._mutate(mutate, f"Purchase order '{code}' berhasil dibuat.")

    def delete_order(self, order_id: UUID) -> None:
        def mutate(session: Session) -> None:
            self._require("delete")
            order = self._get_order(session, order_id)
            session.delete(order)

        self._mutate(mutate, "Purchase order berhasil dihapus.")

    # ------------------------------------------------------------------
    # Data access helpers
    # ------------------------------------------------------------------
    def _load_orders(self, session: Session) -> List[PurchaseOrderSnapshot]:
        query = session.query(PurchaseOrder).options(
            joinedload(PurchaseOrder.vendor),
            joinedload(PurchaseOrder.warehouse),
            joinedload(PurchaseOrder.lines).joinedload(PurchaseOrderLine.product),
        )
        search = self.state.search_query.strip()
        if search:
            like = f"%{search}%"
            query = query.filter(
                or_(
                    PurchaseOrder.code.ilike(like),
                    PurchaseOrder.note.ilike(like),
                )
            )
        query = self.scope.apply(query, PurchaseOrder)
        orders = query.order_by(PurchaseOrder.id.desc()).all()
        return [self._to_snapshot(order) for order in orders]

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

    def _load_warehouses(self, session: Session) -> List[WarehouseOption]:
        return [
            WarehouseOption(id=warehouse.id, code=warehouse.code, name=warehouse.name)
            for warehouse in load_warehouses(session, self.scope)
        ]

    def _get_order(self, session: Session, order_id: UUID) -> PurchaseOrder:
        order = session.get(PurchaseOrder, order_id)
        if order is None or not self.scope.matches(
            order.company_id, order.branch_id
        ):
            raise ValueError("Purchase order tidak ditemukan pada cabang aktif.")
        return order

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
    def _to_snapshot(order: PurchaseOrder) -> PurchaseOrderSnapshot:
        summaries = [
            f"{line.product.name if line.product else '?'} x {line.quantity}"
            for line in order.lines
        ]
        total = sum(
            (line.quantity * line.unit_price for line in order.lines), Decimal("0")
        )
        return PurchaseOrderSnapshot(
            id=order.id,
            code=order.code,
            order_date=order.order_date.isoformat() if order.order_date else "",
            vendor_name=order.vendor.name if order.vendor else "-",
            warehouse_name=order.warehouse.name if order.warehouse else "-",
            status=order.status.value,
            note=order.note or "",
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
            logger.warning("Purchase order operation rejected: %s", exc)
        except IntegrityError as exc:
            self.state.error_message = (
                "Data duplikat atau melanggar aturan integritas."
            )
            logger.warning("Purchase order operation integrity error: %s", exc)
        except Exception:
            logger.exception("Unexpected error during purchase order operation")
            self.state.error_message = "Terjadi kesalahan tak terduga."
        else:
            self.state.success_message = success_message
        self.refresh()

    def _notify(self) -> None:
        if self.on_change:
            self.on_change()
