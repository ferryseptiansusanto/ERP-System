# ---- file: modules/master_data/uom/uom_logic.py ----
from __future__ import annotations
from uuid import UUID

import logging
from decimal import Decimal, InvalidOperation
from typing import Callable, List, Optional

from sqlalchemy import or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from core.base_logic import BaseLogic
from core.database import get_db_session
from model.models import UnitOfMeasure
from modules.master_data.uom.uom_state import UomSnapshot, UomState

logger = logging.getLogger(__name__)


class UomLogic(BaseLogic):
    """Business logic and data access for the Unit of Measure module."""

    def __init__(self, state: UomState, on_change: Callable[[], None]) -> None:
        super().__init__(state, on_change)

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------
    def refresh(self) -> None:
        """Load units of measure from the database."""
        self.state.is_loading = True
        self._notify()
        try:
            with get_db_session() as session:
                self.state.uoms = self._load_uoms(session)
        except Exception:
            logger.exception("Failed to load UoM data")
            self.state.error_message = "Gagal memuat data satuan."
        finally:
            self.state.is_loading = False
        self._notify()

    def set_search(self, query: str) -> None:
        """Update the search filter and reload the UoM list."""
        self.state.search_query = (query or "").strip()
        self.refresh()

    def create_uom(
        self,
        code: str,
        name: str,
        ratio_to_base: str,
        is_active: bool,
    ) -> None:
        code = code.strip()
        name = name.strip()

        def mutate(session: Session) -> None:
            if not code or not name:
                raise ValueError("Kode dan nama satuan wajib diisi.")
            ratio = self._parse_decimal(ratio_to_base, "Rasio ke satuan dasar")
            if session.query(UnitOfMeasure).filter(UnitOfMeasure.code == code).first():
                raise ValueError(f"Kode satuan '{code}' sudah digunakan.")
            session.add(
                UnitOfMeasure(
                    code=code,
                    name=name,
                    ratio_to_base=ratio,
                    is_active=is_active,
                )
            )

        self._mutate(mutate, f"Satuan '{name}' berhasil ditambahkan.")

    def update_uom(
        self,
        uom_id: Optional[UUID],
        name: str,
        ratio_to_base: str,
        is_active: bool,
    ) -> None:
        name = name.strip()

        def mutate(session: Session) -> None:
            if not name:
                raise ValueError("Nama satuan wajib diisi.")
            ratio = self._parse_decimal(ratio_to_base, "Rasio ke satuan dasar")
            uom = self._get_uom(session, uom_id)
            uom.name = name
            uom.ratio_to_base = ratio
            uom.is_active = is_active

        self._mutate(mutate, "Data satuan berhasil diperbarui.")

    def delete_uom(self, uom_id: UUID) -> None:
        def mutate(session: Session) -> None:
            uom = self._get_uom(session, uom_id)
            if uom.products:
                raise ValueError(
                    "Satuan masih digunakan oleh produk dan tidak dapat dihapus."
                )
            session.delete(uom)

        self._mutate(mutate, "Satuan berhasil dihapus.")

    # ------------------------------------------------------------------
    # Data access helpers
    # ------------------------------------------------------------------
    def _load_uoms(self, session: Session) -> List[UomSnapshot]:
        query = session.query(UnitOfMeasure)
        search = self.state.search_query.strip()
        if search:
            like = f"%{search}%"
            query = query.filter(
                or_(
                    UnitOfMeasure.code.ilike(like),
                    UnitOfMeasure.name.ilike(like),
                )
            )
        uoms = query.order_by(UnitOfMeasure.name).all()
        return [self._to_snapshot(uom) for uom in uoms]

    def _get_uom(self, session: Session, uom_id: UUID) -> UnitOfMeasure:
        uom = session.get(UnitOfMeasure, uom_id)
        if uom is None:
            raise ValueError("Satuan tidak ditemukan.")
        return uom

    @staticmethod
    def _to_snapshot(uom: UnitOfMeasure) -> UomSnapshot:
        return UomSnapshot(
            id=uom.id,
            code=uom.code,
            name=uom.name,
            ratio_to_base=uom.ratio_to_base,
            is_active=uom.is_active,
        )

    @staticmethod
    def _parse_decimal(value: str, field_label: str) -> Decimal:
        raw = (value or "").strip().replace(",", "")
        if raw == "":
            return Decimal("1")
        try:
            return Decimal(raw)
        except (InvalidOperation, ValueError) as exc:
            raise ValueError(f"{field_label} harus berupa angka yang valid.") from exc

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
            logger.warning("UoM operation rejected: %s", exc)
        except IntegrityError as exc:
            self.state.error_message = (
                "Data duplikat atau melanggar aturan integritas."
            )
            logger.warning("UoM operation integrity error: %s", exc)
        except Exception:
            logger.exception("Unexpected error during UoM operation")
            self.state.error_message = "Terjadi kesalahan tak terduga."
        else:
            self.state.success_message = success_message
        self.refresh()

    def _notify(self) -> None:
        if self.on_change:
            self.on_change()
