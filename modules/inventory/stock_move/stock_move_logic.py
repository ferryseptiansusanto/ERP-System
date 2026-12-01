# ---- file: modules/inventory/stock_move/stock_move_logic.py ----
from __future__ import annotations
from uuid import UUID

import logging
from decimal import Decimal
from typing import TYPE_CHECKING
from typing import Callable, List, Optional, Tuple

from sqlalchemy import or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from core.access_scope import AccessScope
from core.base_logic import BaseLogic
from core.database import get_db_session
from core.parsing import parse_decimal
from model.models import (
    DocumentStatus,
    Product,
    StockMove,
    StockMoveLine,
    StockMoveType,
    Warehouse,
)
from modules.inventory.inventory_service import get_on_hand
from modules.inventory.stock_move.stock_move_state import (
    ProductOption,
    StockMoveSnapshot,
    StockMoveState,
    WarehouseOption,
)

if TYPE_CHECKING:
    from core.permissions import EffectivePermissions

logger = logging.getLogger(__name__)


class StockMoveLogic(BaseLogic):
    """Business logic and data access for the Stock Move module."""

    module_id = "inventory_stock_move"

    def __init__(
        self,
        state: StockMoveState,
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
        """Load products, warehouses, and stock moves from the database."""
        self.state.is_loading = True
        self._notify()
        try:
            with get_db_session() as session:
                self.state.products = self._load_products(session)
                self.state.warehouses = self._load_warehouses(session)
                self.state.moves = self._load_moves(session)
        except Exception:
            logger.exception("Failed to load stock move data")
            self.state.error_message = "Gagal memuat data mutasi stok."
        finally:
            self.state.is_loading = False
        self._notify()

    def set_search(self, query: str) -> None:
        """Update the search filter and reload the stock move list."""
        self.state.search_query = (query or "").strip()
        self.refresh()

    def create_move(
        self,
        code: str,
        move_type: str,
        warehouse_id: Optional[UUID],
        destination_warehouse_id: Optional[UUID],
        reference: str,
        note: str,
        lines: List[Tuple[Optional[UUID], str]],
    ) -> None:
        code = code.strip()
        reference = reference.strip()
        note = note.strip()

        try:
            parsed_type = StockMoveType(move_type)
        except ValueError:
            raise ValueError("Tipe mutasi stok tidak valid.")

        def mutate(session: Session) -> None:
            self._require("create")
            self.scope.require_branch("menyimpan data")
            if not code:
                raise ValueError("Nomor dokumen wajib diisi.")
            if not warehouse_id:
                raise ValueError("Gudang asal wajib dipilih.")
            if (
                parsed_type == StockMoveType.TRANSFER
                and not destination_warehouse_id
            ):
                raise ValueError("Gudang tujuan wajib dipilih untuk transfer.")
            if session.query(StockMove).filter(StockMove.code == code).first():
                raise ValueError(f"Nomor dokumen '{code}' sudah digunakan.")
            warehouse = session.get(Warehouse, warehouse_id)
            if warehouse is None or not self.scope.matches_company(
                warehouse.company_id
            ):
                raise ValueError("Gudang asal tidak ditemukan pada perusahaan aktif.")
            if destination_warehouse_id:
                destination = session.get(Warehouse, destination_warehouse_id)
                if destination is None or not self.scope.matches_company(
                    destination.company_id
                ):
                    raise ValueError(
                        "Gudang tujuan tidak ditemukan pada perusahaan aktif."
                    )

            parsed_lines = self._parse_lines(session, lines)

            # Validate sufficient stock for OUT and TRANSFER (source side).
            if parsed_type in (StockMoveType.OUT, StockMoveType.TRANSFER):
                for product_id, quantity in parsed_lines:
                    on_hand = get_on_hand(
                        session, product_id, warehouse_id, scope=self.scope
                    )
                    if quantity > on_hand:
                        raise ValueError(
                            f"Stok tidak mencukupi untuk salah satu produk "
                            f"(tersedia: {on_hand})."
                        )

            move = StockMove(
                **self.scope.stamp(),
                code=code,
                move_type=parsed_type,
                warehouse_id=warehouse_id,
                destination_warehouse_id=destination_warehouse_id,
                reference=reference or None,
                note=note or None,
                status=DocumentStatus.DONE,
            )
            for product_id, quantity in parsed_lines:
                move.lines.append(
                    StockMoveLine(product_id=product_id, quantity=quantity)
                )
            session.add(move)

        self._mutate(mutate, f"Mutasi stok '{code}' berhasil dibuat.")

    def delete_move(self, move_id: UUID) -> None:
        def mutate(session: Session) -> None:
            self._require("delete")
            move = self._get_move(session, move_id)
            session.delete(move)

        self._mutate(mutate, "Mutasi stok berhasil dihapus.")

    # ------------------------------------------------------------------
    # Data access helpers
    # ------------------------------------------------------------------
    def _load_moves(self, session: Session) -> List[StockMoveSnapshot]:
        query = session.query(StockMove).options(
            joinedload(StockMove.warehouse),
            joinedload(StockMove.destination_warehouse),
            joinedload(StockMove.lines).joinedload(StockMoveLine.product),
        )
        search = self.state.search_query.strip()
        if search:
            like = f"%{search}%"
            query = query.filter(
                or_(
                    StockMove.code.ilike(like),
                    StockMove.reference.ilike(like),
                )
            )
        query = self.scope.apply(query, StockMove)
        moves = query.order_by(StockMove.id.desc()).all()
        return [self._to_snapshot(move) for move in moves]

    def _load_products(self, session: Session) -> List[ProductOption]:
        # scope-exempt: Product adalah master data global (tanpa company_id).
        products = session.query(Product).order_by(Product.name).all()
        return [
            ProductOption(id=product.id, sku=product.sku, name=product.name)
            for product in products
        ]

    def _load_warehouses(self, session: Session) -> List[WarehouseOption]:
        query = session.query(Warehouse).order_by(Warehouse.name)
        query = self.scope.apply_company(query, Warehouse)
        warehouses = query.all()
        return [
            WarehouseOption(id=warehouse.id, code=warehouse.code, name=warehouse.name)
            for warehouse in warehouses
        ]

    def _get_move(self, session: Session, move_id: UUID) -> StockMove:
        move = session.get(StockMove, move_id)
        if move is None or not self.scope.matches(
            move.company_id, move.branch_id
        ):
            raise ValueError("Mutasi stok tidak ditemukan pada cabang aktif.")
        return move

    def _parse_lines(
        self, session: Session, lines: List[Tuple[Optional[UUID], str]]
    ) -> List[Tuple[Optional[UUID], Decimal]]:
        if not lines:
            raise ValueError("Minimal satu baris produk wajib diisi.")
        parsed: List[Tuple[UUID, Decimal]] = []
        for product_id, raw_quantity in lines:
            if not product_id:
                raise ValueError("Produk pada baris mutasi wajib dipilih.")
            if session.get(Product, product_id) is None:
                raise ValueError("Salah satu produk tidak ditemukan.")
            quantity = parse_decimal(raw_quantity, "Kuantitas")
            if quantity <= 0:
                raise ValueError("Kuantitas harus lebih besar dari nol.")
            parsed.append((product_id, quantity))
        return parsed

    @staticmethod
    def _to_snapshot(move: StockMove) -> StockMoveSnapshot:
        summaries = [
            f"{line.product.name if line.product else '?'} x {line.quantity}"
            for line in move.lines
        ]
        return StockMoveSnapshot(
            id=move.id,
            code=move.code,
            move_type=move.move_type.value,
            warehouse_name=move.warehouse.name if move.warehouse else "-",
            destination_warehouse_name=(
                move.destination_warehouse.name
                if move.destination_warehouse
                else ""
            ),
            reference=move.reference or "",
            note=move.note or "",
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
            logger.warning("Stock move operation rejected: %s", exc)
        except IntegrityError as exc:
            self.state.error_message = (
                "Data duplikat atau melanggar aturan integritas."
            )
            logger.warning("Stock move operation integrity error: %s", exc)
        except Exception:
            logger.exception("Unexpected error during stock move operation")
            self.state.error_message = "Terjadi kesalahan tak terduga."
        else:
            self.state.success_message = success_message
        self.refresh()

    def _notify(self) -> None:
        if self.on_change:
            self.on_change()
