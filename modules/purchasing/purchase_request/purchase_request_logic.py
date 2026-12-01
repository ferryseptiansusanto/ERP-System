# ---- file: modules/purchasing/purchase_request/purchase_request_logic.py ----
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
    Product,
    PurchaseRequest,
    PurchaseRequestLine,
    Warehouse,
)
from modules.purchasing.purchasing_options import ProductOption, WarehouseOption
from modules.purchasing.purchasing_service import (
    load_products,
    load_warehouses,
    parse_date,
    parse_decimal,
)
from modules.purchasing.purchase_request.purchase_request_state import (
    PurchaseRequestSnapshot,
    PurchaseRequestState,
)

if TYPE_CHECKING:
    from core.permissions import EffectivePermissions

logger = logging.getLogger(__name__)


class PurchaseRequestLogic(BaseLogic):
    """Business logic and data access for the Purchase Request module."""

    module_id = "purchasing_purchase_request"

    def __init__(
        self,
        state: PurchaseRequestState,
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
        """Load products, warehouses, and purchase requests."""
        self.state.is_loading = True
        self._notify()
        try:
            with get_db_session() as session:
                self.state.products = self._load_products(session)
                self.state.warehouses = self._load_warehouses(session)
                self.state.requests = self._load_requests(session)
        except Exception:
            logger.exception("Failed to load purchase request data")
            self.state.error_message = "Gagal memuat data purchase request."
        finally:
            self.state.is_loading = False
        self._notify()

    def set_search(self, query: str) -> None:
        """Update the search filter and reload the list."""
        self.state.search_query = (query or "").strip()
        self.refresh()

    def create_request(
        self,
        code: str,
        request_date: str,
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
            if not warehouse_id:
                raise ValueError("Gudang wajib dipilih.")
            warehouse = session.get(Warehouse, warehouse_id)
            if warehouse is None or not self.scope.matches_company(
                warehouse.company_id
            ):
                raise ValueError("Gudang tidak ditemukan pada perusahaan aktif.")
            if (
                session.query(PurchaseRequest)
                .filter(PurchaseRequest.code == code)
                .first()
            ):
                raise ValueError(f"Nomor dokumen '{code}' sudah digunakan.")

            parsed_date = parse_date(request_date)
            parsed_lines = self._parse_lines(session, lines)

            request = PurchaseRequest(
                **self.scope.stamp(),
                code=code,
                request_date=parsed_date,
                warehouse_id=warehouse_id,
                note=note or None,
                status=DocumentStatus.DRAFT,
            )
            for product_id, quantity in parsed_lines:
                request.lines.append(
                    PurchaseRequestLine(product_id=product_id, quantity=quantity)
                )
            session.add(request)

        self._mutate(mutate, f"Purchase request '{code}' berhasil dibuat.")

    def delete_request(self, request_id: UUID) -> None:
        def mutate(session: Session) -> None:
            self._require("delete")
            request = self._get_request(session, request_id)
            session.delete(request)

        self._mutate(mutate, "Purchase request berhasil dihapus.")

    # ------------------------------------------------------------------
    # Data access helpers
    # ------------------------------------------------------------------
    def _load_requests(self, session: Session) -> List[PurchaseRequestSnapshot]:
        query = session.query(PurchaseRequest).options(
            joinedload(PurchaseRequest.warehouse),
            joinedload(PurchaseRequest.lines).joinedload(PurchaseRequestLine.product),
        )
        search = self.state.search_query.strip()
        if search:
            like = f"%{search}%"
            query = query.filter(
                or_(
                    PurchaseRequest.code.ilike(like),
                    PurchaseRequest.note.ilike(like),
                )
            )
        query = self.scope.apply(query, PurchaseRequest)
        requests = query.order_by(PurchaseRequest.id.desc()).all()
        return [self._to_snapshot(request) for request in requests]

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

    def _get_request(self, session: Session, request_id: UUID) -> PurchaseRequest:
        request = session.get(PurchaseRequest, request_id)
        if request is None or not self.scope.matches(
            request.company_id, request.branch_id
        ):
            raise ValueError("Purchase request tidak ditemukan pada cabang aktif.")
        return request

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
    def _to_snapshot(request: PurchaseRequest) -> PurchaseRequestSnapshot:
        summaries = [
            f"{line.product.name if line.product else '?'} x {line.quantity}"
            for line in request.lines
        ]
        return PurchaseRequestSnapshot(
            id=request.id,
            code=request.code,
            request_date=request.request_date.isoformat()
            if request.request_date
            else "",
            warehouse_name=request.warehouse.name if request.warehouse else "-",
            status=request.status.value,
            note=request.note or "",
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
            logger.warning("Purchase request operation rejected: %s", exc)
        except IntegrityError as exc:
            self.state.error_message = (
                "Data duplikat atau melanggar aturan integritas."
            )
            logger.warning("Purchase request operation integrity error: %s", exc)
        except Exception:
            logger.exception("Unexpected error during purchase request operation")
            self.state.error_message = "Terjadi kesalahan tak terduga."
        else:
            self.state.success_message = success_message
        self.refresh()

    def _notify(self) -> None:
        if self.on_change:
            self.on_change()
