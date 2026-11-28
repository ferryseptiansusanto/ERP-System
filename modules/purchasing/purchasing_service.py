# ---- file: modules/purchasing/purchasing_service.py ----
from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import List

from sqlalchemy.orm import Session

from model.models import Partner, Product, Warehouse


def parse_decimal(value: str, field_label: str) -> Decimal:
    """Parse a user-supplied decimal string, defaulting empty input to zero."""
    raw = (value or "").strip().replace(",", "")
    if raw == "":
        return Decimal("0")
    try:
        return Decimal(raw)
    except (InvalidOperation, ValueError) as exc:
        raise ValueError(f"{field_label} harus berupa angka yang valid.") from exc


def parse_date(value: str) -> date:
    """Parse a YYYY-MM-DD date string, defaulting empty input to today."""
    raw = (value or "").strip()
    if not raw:
        return date.today()
    try:
        return datetime.strptime(raw, "%Y-%m-%d").date()
    except ValueError as exc:
        raise ValueError("Tanggal harus dalam format YYYY-MM-DD.") from exc


def load_vendors(session: Session) -> List[Partner]:
    """Return vendors (partners flagged as vendor) ordered by name."""
    return (
        session.query(Partner)
        .filter(Partner.is_vendor.is_(True))
        .order_by(Partner.name)
        .all()
    )


def load_products(session: Session) -> List[Product]:
    """Return active products ordered by name."""
    return session.query(Product).order_by(Product.name).all()


def load_warehouses(session: Session) -> List[Warehouse]:
    """Return warehouses ordered by name."""
    return session.query(Warehouse).order_by(Warehouse.name).all()
