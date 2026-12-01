# ---- file: modules/purchasing/purchasing_service.py ----
from __future__ import annotations

from typing import List

from sqlalchemy.orm import Session

from core.access_scope import AccessScope

# ``parse_date``/``parse_decimal`` live in ``core.parsing`` so every module
# shares one implementation; they stay importable from here for convenience.
from core.parsing import parse_date, parse_decimal
from model.models import Partner, Product, Warehouse


def load_vendors(session: Session) -> List[Partner]:
    """Return vendors (partners flagged as vendor) ordered by name."""
    # scope-exempt: Partner adalah master data global (tanpa company_id).
    return (
        session.query(Partner)
        .filter(Partner.is_vendor.is_(True))
        .order_by(Partner.name)
        .all()
    )


def load_products(session: Session) -> List[Product]:
    """Return active products ordered by name."""
    # scope-exempt: Product adalah master data global (tanpa company_id).
    return session.query(Product).order_by(Product.name).all()


def load_warehouses(session: Session, scope: AccessScope) -> List[Warehouse]:
    """Return warehouses of the active company, ordered by name.

    ``scope`` is mandatory: warehouses are company-level master data.
    """
    query = session.query(Warehouse).order_by(Warehouse.name)
    query = scope.apply_company(query, Warehouse)
    return query.all()
