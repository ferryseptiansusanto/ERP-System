# ---- file: modules/master_data/contact/contact_logic.py ----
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
from model.models import Partner
from modules.master_data.contact.contact_state import ContactSnapshot, ContactState

logger = logging.getLogger(__name__)


class ContactLogic(BaseLogic):
    """Business logic and data access for the Contact (Customer & Vendor) module."""

    def __init__(self, state: ContactState, on_change: Callable[[], None]) -> None:
        super().__init__(state, on_change)

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------
    def refresh(self) -> None:
        """Load contacts from the database, then notify the view."""
        self.state.is_loading = True
        self._notify()
        try:
            with get_db_session() as session:
                self.state.contacts = self._load_contacts(session)
        except Exception:
            logger.exception("Failed to load contact data")
            self.state.error_message = "Gagal memuat data kontak."
        finally:
            self.state.is_loading = False
        self._notify()

    def set_search(self, query: str) -> None:
        """Update the search filter and reload the contact list."""
        self.state.search_query = (query or "").strip()
        self.refresh()

    def set_type_filter(self, value: str) -> None:
        """Filter contacts by type: all, customer, or vendor."""
        self.state.type_filter = value or "all"
        self.refresh()

    def create_contact(
        self,
        code: str,
        name: str,
        is_customer: bool,
        is_vendor: bool,
        tax_id: str,
        email: str,
        phone: str,
        address: str,
        payment_term_days: str,
        credit_limit: str,
        is_active: bool,
    ) -> None:
        code = code.strip()
        name = name.strip()
        tax_id = tax_id.strip()
        email = email.strip()
        phone = phone.strip()
        address = address.strip()

        def mutate(session: Session) -> None:
            if not code or not name:
                raise ValueError("Kode dan nama kontak wajib diisi.")
            if not is_customer and not is_vendor:
                raise ValueError("Pilih minimal satu tipe: Customer atau Vendor.")
            if session.query(Partner).filter(Partner.code == code).first():
                raise ValueError(f"Kode kontak '{code}' sudah digunakan.")
            session.add(
                Partner(
                    code=code,
                    name=name,
                    is_customer=is_customer,
                    is_vendor=is_vendor,
                    tax_id=tax_id or None,
                    email=email or None,
                    phone=phone or None,
                    address=address or None,
                    payment_term_days=self._parse_int(
                        payment_term_days, "Termin pembayaran"
                    ),
                    credit_limit=self._parse_decimal(credit_limit, "Limit kredit"),
                    is_active=is_active,
                )
            )

        self._mutate(mutate, f"Kontak '{name}' berhasil ditambahkan.")

    def update_contact(
        self,
        contact_id: Optional[UUID],
        name: str,
        is_customer: bool,
        is_vendor: bool,
        tax_id: str,
        email: str,
        phone: str,
        address: str,
        payment_term_days: str,
        credit_limit: str,
        is_active: bool,
    ) -> None:
        name = name.strip()
        tax_id = tax_id.strip()
        email = email.strip()
        phone = phone.strip()
        address = address.strip()

        def mutate(session: Session) -> None:
            if not name:
                raise ValueError("Nama kontak wajib diisi.")
            if not is_customer and not is_vendor:
                raise ValueError("Pilih minimal satu tipe: Customer atau Vendor.")
            contact = self._get_contact(session, contact_id)
            contact.name = name
            contact.is_customer = is_customer
            contact.is_vendor = is_vendor
            contact.tax_id = tax_id or None
            contact.email = email or None
            contact.phone = phone or None
            contact.address = address or None
            contact.payment_term_days = self._parse_int(
                payment_term_days, "Termin pembayaran"
            )
            contact.credit_limit = self._parse_decimal(credit_limit, "Limit kredit")
            contact.is_active = is_active

        self._mutate(mutate, "Data kontak berhasil diperbarui.")

    def delete_contact(self, contact_id: UUID) -> None:
        def mutate(session: Session) -> None:
            contact = self._get_contact(session, contact_id)
            session.delete(contact)

        self._mutate(mutate, "Kontak berhasil dihapus.")

    # ------------------------------------------------------------------
    # Data access helpers
    # ------------------------------------------------------------------
    def _load_contacts(self, session: Session) -> List[ContactSnapshot]:
        query = session.query(Partner)

        type_filter = self.state.type_filter
        if type_filter == "customer":
            query = query.filter(Partner.is_customer.is_(True))
        elif type_filter == "vendor":
            query = query.filter(Partner.is_vendor.is_(True))

        search = self.state.search_query.strip()
        if search:
            like = f"%{search}%"
            query = query.filter(
                or_(
                    Partner.code.ilike(like),
                    Partner.name.ilike(like),
                    Partner.email.ilike(like),
                    Partner.phone.ilike(like),
                )
            )

        contacts = query.order_by(Partner.name).all()
        return [self._to_snapshot(contact) for contact in contacts]

    def _get_contact(self, session: Session, contact_id: UUID) -> Partner:
        contact = session.get(Partner, contact_id)
        if contact is None:
            raise ValueError("Kontak tidak ditemukan.")
        return contact

    @staticmethod
    def _to_snapshot(contact: Partner) -> ContactSnapshot:
        return ContactSnapshot(
            id=contact.id,
            code=contact.code,
            name=contact.name,
            is_customer=contact.is_customer,
            is_vendor=contact.is_vendor,
            tax_id=contact.tax_id or "",
            email=contact.email or "",
            phone=contact.phone or "",
            address=contact.address or "",
            payment_term_days=contact.payment_term_days,
            credit_limit=contact.credit_limit,
            is_active=contact.is_active,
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
    def _parse_int(value: str, field_label: str) -> int:
        raw = (value or "").strip()
        if raw == "":
            return 0
        try:
            return int(raw)
        except ValueError as exc:
            raise ValueError(f"{field_label} harus berupa bilangan bulat.") from exc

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
            logger.warning("Contact operation rejected: %s", exc)
        except IntegrityError as exc:
            self.state.error_message = (
                "Data duplikat atau melanggar aturan integritas."
            )
            logger.warning("Contact operation integrity error: %s", exc)
        except Exception:
            logger.exception("Unexpected error during contact operation")
            self.state.error_message = "Terjadi kesalahan tak terduga."
        else:
            self.state.success_message = success_message
        self.refresh()

    def _notify(self) -> None:
        if self.on_change:
            self.on_change()
