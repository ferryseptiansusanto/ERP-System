# ---- file: modules/master_data/warehouse/warehouse_logic.py ----
from __future__ import annotations
from uuid import UUID

import logging
from typing import Callable, List, Optional

from sqlalchemy import or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from core.base_logic import BaseLogic
from core.database import get_db_session
from model.models import Company, Warehouse
from modules.master_data.warehouse.warehouse_state import (
    CompanyOption,
    WarehouseSnapshot,
    WarehouseState,
)

logger = logging.getLogger(__name__)


class WarehouseLogic(BaseLogic):
    """Business logic and data access for the Warehouse module."""

    def __init__(self, state: WarehouseState, on_change: Callable[[], None]) -> None:
        super().__init__(state, on_change)

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------
    def refresh(self) -> None:
        """Load companies and warehouses from the database."""
        self.state.is_loading = True
        self._notify()
        try:
            with get_db_session() as session:
                self.state.companies = self._load_companies(session)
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
        company_id: Optional[UUID],
        is_active: bool,
    ) -> None:
        code = code.strip()
        name = name.strip()

        def mutate(session: Session) -> None:
            if not code or not name:
                raise ValueError("Kode dan nama gudang wajib diisi.")
            if not company_id:
                raise ValueError("Perusahaan wajib dipilih.")
            if session.get(Company, company_id) is None:
                raise ValueError("Perusahaan tidak ditemukan.")
            if session.query(Warehouse).filter(Warehouse.code == code).first():
                raise ValueError(f"Kode gudang '{code}' sudah digunakan.")
            session.add(
                Warehouse(
                    code=code,
                    name=name,
                    company_id=company_id,
                    is_active=is_active,
                )
            )

        self._mutate(mutate, f"Gudang '{name}' berhasil ditambahkan.")

    def update_warehouse(
        self,
        warehouse_id: Optional[UUID],
        name: str,
        company_id: Optional[UUID],
        is_active: bool,
    ) -> None:
        name = name.strip()

        def mutate(session: Session) -> None:
            if not name:
                raise ValueError("Nama gudang wajib diisi.")
            if not company_id:
                raise ValueError("Perusahaan wajib dipilih.")
            if session.get(Company, company_id) is None:
                raise ValueError("Perusahaan tidak ditemukan.")
            warehouse = self._get_warehouse(session, warehouse_id)
            warehouse.name = name
            warehouse.company_id = company_id
            warehouse.is_active = is_active

        self._mutate(mutate, "Data gudang berhasil diperbarui.")

    def delete_warehouse(self, warehouse_id: UUID) -> None:
        def mutate(session: Session) -> None:
            warehouse = self._get_warehouse(session, warehouse_id)
            session.delete(warehouse)

        self._mutate(mutate, "Gudang berhasil dihapus.")

    # ------------------------------------------------------------------
    # Data access helpers
    # ------------------------------------------------------------------
    def _load_warehouses(self, session: Session) -> List[WarehouseSnapshot]:
        query = session.query(Warehouse).options(joinedload(Warehouse.company))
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

    def _load_companies(self, session: Session) -> List[CompanyOption]:
        companies = session.query(Company).order_by(Company.name).all()
        return [
            CompanyOption(id=company.id, code=company.code, name=company.name)
            for company in companies
        ]

    def _get_warehouse(self, session: Session, warehouse_id: UUID) -> Warehouse:
        warehouse = session.get(Warehouse, warehouse_id)
        if warehouse is None:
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
