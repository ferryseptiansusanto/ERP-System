# ---- file: modules/master_data/warehouse/warehouse_logic.py ----
from __future__ import annotations
from uuid import UUID

import logging
from typing import TYPE_CHECKING, Callable, List, Optional

from sqlalchemy import or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from core.access_scope import AccessScope
from core.base_logic import BaseLogic
from core.database import get_db_session
from model.models import Company, Warehouse
from modules.master_data.warehouse.warehouse_state import (
    WarehouseSnapshot,
    WarehouseState,
)

if TYPE_CHECKING:
    from core.permissions import EffectivePermissions

logger = logging.getLogger(__name__)


class WarehouseLogic(BaseLogic):
    """Business logic and data access for the Warehouse module.

    Warehouses are company-level master data: every row belongs to exactly one
    company, so reads are filtered with ``AccessScope.apply_company`` and
    writes stamp the active company instead of accepting a company id from the
    form.
    """

    module_id = "master_data_warehouse"

    def __init__(
        self,
        state: WarehouseState,
        on_change: Callable[[], None],
        scope: Optional[AccessScope] = None,
        permissions: Optional["EffectivePermissions"] = None,
    ) -> None:
        super().__init__(state, on_change, permissions=permissions)
        # Explicit None check: an unrestricted scope is a valid value and must
        # not be replaced by the deny-all default.
        self.scope = scope if scope is not None else AccessScope.unresolved()

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------
    def refresh(self) -> None:
        """Load the warehouses visible in the active company."""
        self.state.is_loading = True
        self._notify()
        try:
            with get_db_session() as session:
                self.state.warehouses = self._load_warehouses(session)
        except Exception:
            logger.exception("Failed to load warehouse data")
            self.state.error_message = "Gagal memuat data gudang."
        finally:
            self.state.is_loading = False
        self._notify()

    def set_search(self, query: str) -> None:
        """Update the search filter and reload the warehouse list."""
        self.state.search_query = (query or "").strip()
        self.refresh()

    def create_warehouse(
        self,
        code: str,
        name: str,
        is_active: bool,
        company_id: Optional[UUID] = None,
    ) -> None:
        """Create a warehouse inside the active company.

        ``company_id`` only exists for scripts/tests that build the logic
        without a scope. The UI never sends it: the owning company is resolved
        from ``AccessScope``, never from a form field.
        """
        code = code.strip()
        name = name.strip()

        def mutate(session: Session) -> None:
            self._require("create")
            self.scope.require_company("menyimpan gudang")
            if not code or not name:
                raise ValueError("Kode dan nama gudang wajib diisi.")
            resolved_company_id = (
                self.scope.stamp_company().get("company_id") or company_id
            )
            if not resolved_company_id:
                raise ValueError("Perusahaan aktif wajib dipilih.")
            if session.get(Company, resolved_company_id) is None:
                raise ValueError("Perusahaan tidak ditemukan.")
            if session.query(Warehouse).filter(Warehouse.code == code).first():
                raise ValueError(f"Kode gudang '{code}' sudah digunakan.")
            session.add(
                Warehouse(
                    code=code,
                    name=name,
                    company_id=resolved_company_id,
                    is_active=is_active,
                )
            )

        self._mutate(mutate, f"Gudang '{name}' berhasil ditambahkan.")

    def update_warehouse(
        self,
        warehouse_id: Optional[UUID],
        name: str,
        is_active: bool,
        company_id: Optional[UUID] = None,
    ) -> None:
        """Update a warehouse that belongs to the active company."""
        name = name.strip()

        def mutate(session: Session) -> None:
            self._require("update")
            self.scope.require_company("mengubah gudang")
            if not name:
                raise ValueError("Nama gudang wajib diisi.")
            warehouse = self._get_warehouse(session, warehouse_id)
            resolved_company_id = (
                self.scope.stamp_company().get("company_id") or company_id
            )
            if not resolved_company_id:
                raise ValueError("Perusahaan aktif wajib dipilih.")
            if session.get(Company, resolved_company_id) is None:
                raise ValueError("Perusahaan tidak ditemukan.")
            warehouse.name = name
            warehouse.company_id = resolved_company_id
            warehouse.is_active = is_active

        self._mutate(mutate, "Data gudang berhasil diperbarui.")

    def delete_warehouse(self, warehouse_id: UUID) -> None:
        def mutate(session: Session) -> None:
            self._require("delete")
            warehouse = self._get_warehouse(session, warehouse_id)
            session.delete(warehouse)

        self._mutate(mutate, "Gudang berhasil dihapus.")

    # ------------------------------------------------------------------
    # Data access helpers
    # ------------------------------------------------------------------
    def _load_warehouses(self, session: Session) -> List[WarehouseSnapshot]:
        query = session.query(Warehouse).options(joinedload(Warehouse.company))
        query = self.scope.apply_company(query, Warehouse)
        search = self.state.search_query.strip()
        if search:
            like = f"%{search}%"
            query = query.filter(
                or_(
                    Warehouse.code.ilike(like),
                    Warehouse.name.ilike(like),
                )
            )
        warehouses = query.order_by(Warehouse.name).all()
        return [self._to_snapshot(warehouse) for warehouse in warehouses]

    def _get_warehouse(self, session: Session, warehouse_id: UUID) -> Warehouse:
        warehouse = session.get(Warehouse, warehouse_id)
        if warehouse is None:
            raise ValueError("Gudang tidak ditemukan.")
        # Defence in depth: the list is already scoped, but a cached view could
        # still hold an id that belongs to another company.
        if (
            not self.scope.is_unrestricted
            and self.scope.company_id is not None
            and warehouse.company_id != self.scope.company_id
        ):
            raise ValueError("Gudang tidak ditemukan.")
        return warehouse

    @staticmethod
    def _to_snapshot(warehouse: Warehouse) -> WarehouseSnapshot:
        return WarehouseSnapshot(
            id=warehouse.id,
            code=warehouse.code,
            name=warehouse.name,
            company_id=warehouse.company_id,
            company_name=warehouse.company.name if warehouse.company else "-",
            is_active=warehouse.is_active,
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
            with get_db_session() as session:
                operation(session)
        except ValueError as exc:
            self.state.error_message = str(exc)
            logger.warning("Warehouse operation rejected: %s", exc)
        except IntegrityError as exc:
            self.state.error_message = (
                "Data duplikat atau melanggar aturan integritas."
            )
            logger.warning("Warehouse operation integrity error: %s", exc)
        except Exception:
            logger.exception("Unexpected error during warehouse operation")
            self.state.error_message = "Terjadi kesalahan tak terduga."
        else:
            self.state.success_message = success_message
        self.refresh()

    def _notify(self) -> None:
        if self.on_change:
            self.on_change()
