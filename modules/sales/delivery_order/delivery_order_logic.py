# ---- file: modules/sales/delivery_order/delivery_order_logic.py ----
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
    DeliveryOrder,
    DeliveryOrderLine,
    DocumentStatus,
    Partner,
    Product,
    StockMove,
    StockMoveLine,
    StockMoveType,
    Warehouse,
)
from modules.inventory.inventory_service import get_on_hand
from modules.sales.delivery_order.delivery_order_state import (
    DeliveryOrderSnapshot,
    DeliveryOrderState,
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


class DeliveryOrderLogic(BaseLogic):
    """Business logic and data access for the Delivery Order module."""

    module_id = "sales_delivery_order"

    def __init__(
        self,
        state: DeliveryOrderState,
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
        """Load customers, products, warehouses, and delivery orders."""
        self.state.is_loading = True
        self._notify()
        try:
            with get_db_session() as session:
                self.state.customers = self._load_customers(session)
                self.state.products = self._load_products(session)
                self.state.warehouses = self._load_warehouses(session)
                self.state.orders = self._load_orders(session)
        except Exception:
            logger.exception("Failed to load delivery order data")
            self.state.error_message = "Gagal memuat data delivery order."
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
        delivery_date: str,
        customer_id: Optional[UUID],
        warehouse_id: Optional[UUID],
        note: str,
        lines: List[Tuple[Optional[UUID], str]],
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
            if not warehouse_id:
                raise ValueError("Gudang wajib dipilih.")
            if session.get(Partner, customer_id) is None:
                raise ValueError("Customer tidak ditemukan.")
            warehouse = session.get(Warehouse, warehouse_id)
            if warehouse is None or not self.scope.matches_company(
                warehouse.company_id
            ):
                raise ValueError("Gudang tidak ditemukan pada perusahaan aktif.")
            if session.query(DeliveryOrder).filter(DeliveryOrder.code == code).first():
                raise ValueError(f"Nomor dokumen '{code}' sudah digunakan.")

            parsed_date = parse_date(delivery_date)
            parsed_lines = self._parse_lines(session, lines)

            order = DeliveryOrder(
                **self.scope.stamp(),
                code=code,
                delivery_date=parsed_date,
                customer_id=customer_id,
                warehouse_id=warehouse_id,
                note=note or None,
                status=DocumentStatus.DRAFT,
            )
            for product_id, quantity in parsed_lines:
                order.lines.append(
                    DeliveryOrderLine(product_id=product_id, quantity=quantity)
                )
            session.add(order)

        self._mutate(mutate, f"Delivery order '{code}' berhasil dibuat.")

    def validate_order(self, order_id: UUID) -> None:
        """Process a draft delivery order and create a stock move (OUT)."""

        def mutate(session: Session) -> None:
            order = self._get_order(session, order_id)
            if order.status != DocumentStatus.DRAFT:
                raise ValueError("Hanya delivery order berstatus draft yang dapat diproses.")

            # Validate sufficient stock before creating the move.
            for line in order.lines:
                on_hand = get_on_hand(
                    session, line.product_id, order.warehouse_id, scope=self.scope
                )
                if line.quantity > on_hand:
                    raise ValueError(
                        f"Stok tidak mencukupi untuk salah satu produk "
                        f"(tersedia: {on_hand})."
                    )

            move = StockMove(
                **self.scope.stamp(),
                code=f"DO-{order.code}",
                move_type=StockMoveType.OUT,
                warehouse_id=order.warehouse_id,
                reference=order.code,
                note=f"Pengiriman barang dari delivery order {order.code}",
                status=DocumentStatus.DONE,
            )
            for line in order.lines:
                move.lines.append(
                    StockMoveLine(
                        product_id=line.product_id, quantity=line.quantity
                    )
                )
            session.add(move)

            order.status = DocumentStatus.DONE

        self._mutate(mutate, "Delivery order berhasil diproses.")

    def delete_order(self, order_id: UUID) -> None:
        def mutate(session: Session) -> None:
            self._require("delete")
            order = self._get_order(session, order_id)
            if order.status == DocumentStatus.DONE:
                raise ValueError(
                    "Delivery order yang sudah diproses tidak dapat dihapus."
                )
            session.delete(order)

        self._mutate(mutate, "Delivery order berhasil dihapus.")

    # ------------------------------------------------------------------
    # Data access helpers
    # ------------------------------------------------------------------
    def _load_orders(self, session: Session) -> List[DeliveryOrderSnapshot]:
        query = session.query(DeliveryOrder).options(
            joinedload(DeliveryOrder.customer),
            joinedload(DeliveryOrder.warehouse),
            joinedload(DeliveryOrder.lines).joinedload(DeliveryOrderLine.product),
        )
        search = self.state.search_query.strip()
        if search:
            like = f"%{search}%"
            query = query.filter(
                or_(
                    DeliveryOrder.code.ilike(like),
                    DeliveryOrder.note.ilike(like),
                )
            )
        query = self.scope.apply(query, DeliveryOrder)
        orders = query.order_by(DeliveryOrder.id.desc()).all()
        return [self._to_snapshot(order) for order in orders]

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

    def _get_order(self, session: Session, order_id: UUID) -> DeliveryOrder:
        order = session.get(DeliveryOrder, order_id)
        if order is None or not self.scope.matches(
            order.company_id, order.branch_id
        ):
            raise ValueError("Delivery order tidak ditemukan pada cabang aktif.")
        return order

    def _parse_lines(
        self, session: Session, lines: List[Tuple[Optional[UUID], str]]
    ) -> List[Tuple[Optional[UUID], Decimal]]:
        if not lines:
            raise ValueError("Minimal satu baris produk wajib diisi.")
        parsed: List[Tuple[UUID, Decimal]] = []
        for product_id, raw_quantity in lines:
            if not product_id:
                raise ValueError("Produk pada baris wajib dipilih.")
            if session.get(Product, product_id) is None:
                raise ValueError("Salah satu produk tidak ditemukan.")
            quantity = parse_decimal(raw_quantity, "Kuantitas")
            if quantity <= 0:
                raise ValueError("Kuantitas harus lebih besar dari nol.")
            parsed.append((product_id, quantity))
        return parsed

    @staticmethod
    def _to_snapshot(order: DeliveryOrder) -> DeliveryOrderSnapshot:
        summaries = [
            f"{line.product.name if line.product else '?'} x {line.quantity}"
            for line in order.lines
        ]
        return DeliveryOrderSnapshot(
            id=order.id,
            code=order.code,
            delivery_date=order.delivery_date.isoformat()
            if order.delivery_date
            else "",
            customer_name=order.customer.name if order.customer else "-",
            warehouse_name=order.warehouse.name if order.warehouse else "-",
            status=order.status.value,
            note=order.note or "",
            lines_summary=", ".join(summaries),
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
            logger.warning("Delivery order operation rejected: %s", exc)
        except IntegrityError as exc:
            self.state.error_message = (
                "Data duplikat atau melanggar aturan integritas."
            )
            logger.warning("Delivery order operation integrity error: %s", exc)
        except Exception:
            logger.exception("Unexpected error during delivery order operation")
            self.state.error_message = "Terjadi kesalahan tak terduga."
        else:
            self.state.success_message = success_message
        self.refresh()

    def _notify(self) -> None:
        if self.on_change:
            self.on_change()
