# ---- file: modules/purchasing/goods_receipt/goods_receipt_logic.py ----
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
    GoodsReceipt,
    GoodsReceiptLine,
    Partner,
    Product,
    StockMove,
    StockMoveLine,
    StockMoveType,
    Warehouse,
)
from modules.purchasing.goods_receipt.goods_receipt_state import (
    GoodsReceiptSnapshot,
    GoodsReceiptState,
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

if TYPE_CHECKING:
    from core.permissions import EffectivePermissions

logger = logging.getLogger(__name__)


class GoodsReceiptLogic(BaseLogic):
    """Business logic and data access for the Goods Receipt module."""

    module_id = "purchasing_goods_receipt"

    def __init__(
        self,
        state: GoodsReceiptState,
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
        """Load vendors, products, warehouses, and goods receipts."""
        self.state.is_loading = True
        self._notify()
        try:
            with get_db_session() as session:
                self.state.vendors = self._load_vendors(session)
                self.state.products = self._load_products(session)
                self.state.warehouses = self._load_warehouses(session)
                self.state.receipts = self._load_receipts(session)
        except Exception:
            logger.exception("Failed to load goods receipt data")
            self.state.error_message = "Gagal memuat data goods receipt."
        finally:
            self.state.is_loading = False
        self._notify()

    def set_search(self, query: str) -> None:
        """Update the search filter and reload the list."""
        self.state.search_query = (query or "").strip()
        self.refresh()

    def create_receipt(
        self,
        code: str,
        receipt_date: str,
        vendor_id: Optional[UUID],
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
            if session.query(GoodsReceipt).filter(GoodsReceipt.code == code).first():
                raise ValueError(f"Nomor dokumen '{code}' sudah digunakan.")

            parsed_date = parse_date(receipt_date)
            parsed_lines = self._parse_lines(session, lines)

            receipt = GoodsReceipt(
                **self.scope.stamp(),
                code=code,
                receipt_date=parsed_date,
                vendor_id=vendor_id,
                warehouse_id=warehouse_id,
                note=note or None,
                status=DocumentStatus.DRAFT,
            )
            for product_id, quantity in parsed_lines:
                receipt.lines.append(
                    GoodsReceiptLine(product_id=product_id, quantity=quantity)
                )
            session.add(receipt)

        self._mutate(mutate, f"Goods receipt '{code}' berhasil dibuat.")

    def validate_receipt(self, receipt_id: UUID) -> None:
        """Process a draft receipt and create a matching stock move (IN)."""

        def mutate(session: Session) -> None:
            receipt = self._get_receipt(session, receipt_id)
            if receipt.status != DocumentStatus.DRAFT:
                raise ValueError("Hanya receipt berstatus draft yang dapat diproses.")

            move = StockMove(
                **self.scope.stamp(),
                code=f"GRN-{receipt.code}",
                move_type=StockMoveType.IN,
                warehouse_id=receipt.warehouse_id,
                reference=receipt.code,
                note=f"Penerimaan barang dari goods receipt {receipt.code}",
                status=DocumentStatus.DONE,
            )
            for line in receipt.lines:
                move.lines.append(
                    StockMoveLine(
                        product_id=line.product_id, quantity=line.quantity
                    )
                )
            session.add(move)

            receipt.status = DocumentStatus.DONE

        self._mutate(mutate, "Goods receipt berhasil diproses.")

    def delete_receipt(self, receipt_id: UUID) -> None:
        def mutate(session: Session) -> None:
            self._require("delete")
            receipt = self._get_receipt(session, receipt_id)
            if receipt.status == DocumentStatus.DONE:
                raise ValueError("Receipt yang sudah diproses tidak dapat dihapus.")
            session.delete(receipt)

        self._mutate(mutate, "Goods receipt berhasil dihapus.")

    # ------------------------------------------------------------------
    # Data access helpers
    # ------------------------------------------------------------------
    def _load_receipts(self, session: Session) -> List[GoodsReceiptSnapshot]:
        query = session.query(GoodsReceipt).options(
            joinedload(GoodsReceipt.vendor),
            joinedload(GoodsReceipt.warehouse),
            joinedload(GoodsReceipt.lines).joinedload(GoodsReceiptLine.product),
        )
        search = self.state.search_query.strip()
        if search:
            like = f"%{search}%"
            query = query.filter(
                or_(
                    GoodsReceipt.code.ilike(like),
                    GoodsReceipt.note.ilike(like),
                )
            )
        query = self.scope.apply(query, GoodsReceipt)
        receipts = query.order_by(GoodsReceipt.id.desc()).all()
        return [self._to_snapshot(receipt) for receipt in receipts]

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

    def _get_receipt(self, session: Session, receipt_id: UUID) -> GoodsReceipt:
        receipt = session.get(GoodsReceipt, receipt_id)
        if receipt is None or not self.scope.matches(
            receipt.company_id, receipt.branch_id
        ):
            raise ValueError("Goods receipt tidak ditemukan pada cabang aktif.")
        return receipt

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
    def _to_snapshot(receipt: GoodsReceipt) -> GoodsReceiptSnapshot:
        summaries = [
            f"{line.product.name if line.product else '?'} x {line.quantity}"
            for line in receipt.lines
        ]
        return GoodsReceiptSnapshot(
            id=receipt.id,
            code=receipt.code,
            receipt_date=receipt.receipt_date.isoformat()
            if receipt.receipt_date
            else "",
            vendor_name=receipt.vendor.name if receipt.vendor else "-",
            warehouse_name=receipt.warehouse.name if receipt.warehouse else "-",
            status=receipt.status.value,
            note=receipt.note or "",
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
            logger.warning("Goods receipt operation rejected: %s", exc)
        except IntegrityError as exc:
            self.state.error_message = (
                "Data duplikat atau melanggar aturan integritas."
            )
            logger.warning("Goods receipt operation integrity error: %s", exc)
        except Exception:
            logger.exception("Unexpected error during goods receipt operation")
            self.state.error_message = "Terjadi kesalahan tak terduga."
        else:
            self.state.success_message = success_message
        self.refresh()

    def _notify(self) -> None:
        if self.on_change:
            self.on_change()
