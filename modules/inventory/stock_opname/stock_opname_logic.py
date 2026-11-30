# ---- file: modules/inventory/stock_opname/stock_opname_logic.py ----
from __future__ import annotations
from uuid import UUID

import logging
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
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
    Product,
    StockMove,
    StockMoveLine,
    StockMoveType,
    StockOpname,
    StockOpnameLine,
    Warehouse,
)
from modules.inventory.inventory_service import get_on_hand
from modules.inventory.stock_opname.stock_opname_state import (
    ProductOption,
    StockOpnameSnapshot,
    StockOpnameState,
    WarehouseOption,
)

if TYPE_CHECKING:
    from core.permissions import EffectivePermissions

logger = logging.getLogger(__name__)


class StockOpnameLogic(BaseLogic):
    """Business logic and data access for the Stock Opname module."""

    module_id = "inventory_stock_opname"

    def __init__(
        self,
        state: StockOpnameState,
        on_change: Callable[[], None],
        scope: Optional[AccessScope] = None,
        permissions: Optional["EffectivePermissions"] = None,
    ) -> None:
        super().__init__(state, on_change, permissions=permissions)
        self.scope = (
            scope if scope is not None else AccessScope.unresolved()
        )

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------
    def refresh(self) -> None:
        """Load products, warehouses, and stock opnames from the database."""
        self.state.is_loading = True
        self._notify()
        try:
            with get_db_session() as session:
                self.state.products = self._load_products(session)
                self.state.warehouses = self._load_warehouses(session)
                self.state.opnames = self._load_opnames(session)
        except Exception:
            logger.exception("Failed to load stock opname data")
            self.state.error_message = "Gagal memuat data stock opname."
        finally:
            self.state.is_loading = False
        self._notify()

    def set_search(self, query: str) -> None:
        """Update the search filter and reload the opname list."""
        self.state.search_query = (query or "").strip()
        self.refresh()

    def create_opname(
        self,
        code: str,
        warehouse_id: Optional[UUID],
        opname_date: str,
        note: str,
        lines: List[Tuple[Optional[UUID], str]],
    ) -> None:
        code = code.strip()
        note = note.strip()

        def mutate(session: Session) -> None:
            self._require("create")
            self.scope.require_branch("menyimpan data")
            if not code:
                raise ValueError("Nomor dokumen opname wajib diisi.")
            if not warehouse_id:
                raise ValueError("Gudang wajib dipilih.")
            if session.get(Warehouse, warehouse_id) is None:
                raise ValueError("Gudang tidak ditemukan.")
            if session.query(StockOpname).filter(StockOpname.code == code).first():
                raise ValueError(f"Nomor dokumen '{code}' sudah digunakan.")

            parsed_date = self._parse_date(opname_date)
            parsed_lines = self._parse_lines(session, warehouse_id, lines)

            opname = StockOpname(
                **self.scope.stamp(),
                code=code,
                warehouse_id=warehouse_id,
                opname_date=parsed_date,
                note=note or None,
                status=DocumentStatus.DRAFT,
            )
            for product_id, system_qty, actual_qty in parsed_lines:
                opname.lines.append(
                    StockOpnameLine(
                        product_id=product_id,
                        system_quantity=system_qty,
                        actual_quantity=actual_qty,
                    )
                )
            session.add(opname)

        self._mutate(mutate, f"Stock opname '{code}' berhasil dibuat.")

    def validate_opname(self, opname_id: UUID) -> None:
        def mutate(session: Session) -> None:
            opname = self._get_opname(session, opname_id)
            if opname.status != DocumentStatus.DRAFT:
                raise ValueError("Hanya opname berstatus draft yang dapat diproses.")

            adjustment_lines = [
                (line.product_id, line.actual_quantity - line.system_quantity)
                for line in opname.lines
                if line.actual_quantity != line.system_quantity
            ]
            if adjustment_lines:
                move = StockMove(
                    code=f"ADJ-{opname.code}",
                    move_type=StockMoveType.ADJUSTMENT,
                    warehouse_id=opname.warehouse_id,
                    reference=opname.code,
                    note=f"Penyesuaian dari stock opname {opname.code}",
                    status=DocumentStatus.DONE,
                )
                for product_id, difference in adjustment_lines:
                    move.lines.append(
                        StockMoveLine(product_id=product_id, quantity=difference)
                    )
                session.add(move)

            opname.status = DocumentStatus.DONE

        self._mutate(mutate, "Stock opname berhasil diproses.")

    def delete_opname(self, opname_id: UUID) -> None:
        def mutate(session: Session) -> None:
            self._require("delete")
            opname = self._get_opname(session, opname_id)
            if opname.status == DocumentStatus.DONE:
                raise ValueError(
                    "Opname yang sudah diproses tidak dapat dihapus."
                )
            session.delete(opname)

        self._mutate(mutate, "Stock opname berhasil dihapus.")

    # ------------------------------------------------------------------
    # Data access helpers
    # ------------------------------------------------------------------
    def _load_opnames(self, session: Session) -> List[StockOpnameSnapshot]:
        query = session.query(StockOpname).options(
            joinedload(StockOpname.warehouse),
            joinedload(StockOpname.lines).joinedload(StockOpnameLine.product),
        )
        search = self.state.search_query.strip()
        if search:
            like = f"%{search}%"
            query = query.filter(
                or_(
                    StockOpname.code.ilike(like),
                    StockOpname.note.ilike(like),
                )
            )
        query = self.scope.apply(query, StockOpname)
        opnames = query.order_by(StockOpname.id.desc()).all()
        return [self._to_snapshot(opname) for opname in opnames]

    def _load_products(self, session: Session) -> List[ProductOption]:
        products = session.query(Product).order_by(Product.name).all()
        return [
            ProductOption(id=product.id, sku=product.sku, name=product.name)
            for product in products
        ]

    def _load_warehouses(self, session: Session) -> List[WarehouseOption]:
        warehouses = session.query(Warehouse).order_by(Warehouse.name).all()
        return [
            WarehouseOption(id=warehouse.id, code=warehouse.code, name=warehouse.name)
            for warehouse in warehouses
        ]

    def _get_opname(self, session: Session, opname_id: UUID) -> StockOpname:
        opname = session.get(StockOpname, opname_id)
        if opname is None or not self.scope.matches(
            opname.company_id, opname.branch_id
        ):
            raise ValueError("Stock opname tidak ditemukan pada cabang aktif.")
        return opname

    def _parse_lines(
        self,
        session: Session,
        warehouse_id: Optional[UUID],
        lines: List[Tuple[Optional[UUID], str]],
    ) -> List[Tuple[Optional[UUID], Decimal, Decimal]]:
        if not lines:
            raise ValueError("Minimal satu baris produk wajib diisi.")
        parsed: List[Tuple[UUID, Decimal, Decimal]] = []
        for product_id, raw_actual in lines:
            if not product_id:
                raise ValueError("Produk pada baris opname wajib dipilih.")
            if session.get(Product, product_id) is None:
                raise ValueError("Salah satu produk tidak ditemukan.")
            actual = self._parse_decimal(raw_actual, "Kuantitas aktual")
            system = get_on_hand(session, product_id, warehouse_id)
            parsed.append((product_id, system, actual))
        return parsed

    @staticmethod
    def _to_snapshot(opname: StockOpname) -> StockOpnameSnapshot:
        summaries = [
            f"{line.product.name if line.product else '?'}: "
            f"{line.system_quantity} → {line.actual_quantity}"
            for line in opname.lines
        ]
        return StockOpnameSnapshot(
            id=opname.id,
            code=opname.code,
            warehouse_name=opname.warehouse.name if opname.warehouse else "-",
            opname_date=opname.opname_date.isoformat()
            if opname.opname_date
            else "",
            status=opname.status.value,
            note=opname.note or "",
            lines_summary="; ".join(summaries),
        )

    @staticmethod
    def _parse_decimal(value: str, field_label: str) -> Decimal:
        raw = (value or "").strip().replace(",", "")
        if raw == "":
            return Decimal("0")
        try:
            return Decimal(raw)
        except (InvalidOperation, ValueError) as exc:
            raise ValueError(f"{field_label} harus berupa angka yang valid.") from exc

    @staticmethod
    def _parse_date(value: str) -> date:
        raw = (value or "").strip()
        if not raw:
            return date.today()
        try:
            return datetime.strptime(raw, "%Y-%m-%d").date()
        except ValueError as exc:
            raise ValueError("Tanggal harus dalam format YYYY-MM-DD.") from exc

    # ------------------------------------------------------------------
    # Mutation wrapper (transaction + messaging)
    # ------------------------------------------------------------------
    def _mutate(
        self, operation: Callable[[Session], None], success_message: str
    ) -> None:
        self.state.error_message = ""
        self.state.success_message = ""
        try:
            with get_db_session() as session:
                operation(session)
        except ValueError as exc:
            self.state.error_message = str(exc)
            logger.warning("Stock opname operation rejected: %s", exc)
        except IntegrityError as exc:
            self.state.error_message = (
                "Data duplikat atau melanggar aturan integritas."
            )
            logger.warning("Stock opname operation integrity error: %s", exc)
        except Exception:
            logger.exception("Unexpected error during stock opname operation")
            self.state.error_message = "Terjadi kesalahan tak terduga."
        else:
            self.state.success_message = success_message
        self.refresh()

    def _notify(self) -> None:
        if self.on_change:
            self.on_change()
