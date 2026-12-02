"""Seed a demo reporting group (``A -> B -> C``) for development and manual tests.

Idempotent: every row is looked up by its natural key first, so running it twice
changes nothing:

    uv run python tools/seed_group_demo.py

What it creates:

* three companies (``DEMO-A``, ``DEMO-B``, ``DEMO-C``),
* one ``LEGAL`` group ``GRP-SEJAHTERA`` (parent ``DEMO-A``) and one
  ``MANAGERIAL`` group without a parent,
* memberships: ``A`` 100 % (root), ``B`` 80 % of ``A``, ``C`` 100 % of ``B``,
* ownership rows so "Hitung Ulang Kepemilikan" has data to work on: ``A`` holds
  80 % of ``B``, an individual holds the other 20 % (the NCI share), ``B`` holds
  100 % of ``C``,
* one product, two partners, and one warehouse as smoke-test master data.
"""

from __future__ import annotations

import sys
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Optional
from uuid import UUID, uuid4

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from sqlalchemy import select  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from core.database import get_db_session  # noqa: E402
from model.base import GroupType  # noqa: E402
from model.company import Company  # noqa: E402
from model.group import (  # noqa: E402
    GroupMembership,
    Ownership,
    ReportingGroup,
    Shareholder,
)
from model.master_data import Partner, Product, Warehouse  # noqa: E402

#: All seeded periods start on the same day, which also keeps the natural keys
#: stable between runs.
DEMO_DATE = date(2026, 1, 1)
REPORTING_CURRENCY = "IDR"

COMPANIES = (
    ("DEMO-A", "PT Demo Alpha", "IDR"),
    ("DEMO-B", "PT Demo Beta", "IDR"),
    ("DEMO-C", "PT Demo Gamma", "USD"),
)


# ----------------------------------------------------------------------
# Lookup-or-create helpers (the reason this script is idempotent)
# ----------------------------------------------------------------------
def _company(session: Session, code: str, name: str, currency: str) -> Company:
    company = session.scalars(select(Company).where(Company.code == code)).first()
    if company is None:
        # The id is assigned up front so dependent rows can reference it
        # without flushing: ``get_db_session`` only commits while a pending
        # change exists, and a flushed row no longer counts as one.
        company = Company(
            id=uuid4(), code=code, name=name, currency_code=currency
        )
        session.add(company)
    return company


def _entity_shareholder(session: Session, company: Company) -> Shareholder:
    """A shareholder row that *is* ``company`` (so it can be a parent)."""
    shareholder = session.scalars(
        select(Shareholder).where(Shareholder.entity_id == company.id)
    ).first()
    if shareholder is None:
        shareholder = Shareholder(
            id=uuid4(),
            shareholder_type="ENTITY",
            name=company.name,
            entity_id=company.id,
        )
        session.add(shareholder)
    return shareholder


def _individual_shareholder(session: Session, name: str) -> Shareholder:
    shareholder = session.scalars(
        select(Shareholder).where(
            Shareholder.name == name, Shareholder.entity_id.is_(None)
        )
    ).first()
    if shareholder is None:
        shareholder = Shareholder(
            id=uuid4(), shareholder_type="INDIVIDUAL", name=name
        )
        session.add(shareholder)
    return shareholder


def _group(
    session: Session,
    code: str,
    name: str,
    group_type: GroupType,
    parent_entity_id: Optional[UUID],
) -> ReportingGroup:
    group = session.scalars(
        select(ReportingGroup).where(ReportingGroup.code == code)
    ).first()
    if group is None:
        group = ReportingGroup(
            id=uuid4(),
            code=code,
            name=name,
            group_type=group_type,
            parent_entity_id=parent_entity_id,
            reporting_currency=REPORTING_CURRENCY,
        )
        session.add(group)
    return group


def _membership(
    session: Session,
    group: ReportingGroup,
    entity_id: UUID,
    parent_entity_id: Optional[UUID],
    pct: str,
) -> bool:
    existing = session.scalars(
        select(GroupMembership).where(
            GroupMembership.group_id == group.id,
            GroupMembership.entity_id == entity_id,
            GroupMembership.effective_from == DEMO_DATE,
        )
    ).first()
    if existing is not None:
        return False
    session.add(
        GroupMembership(
            group_id=group.id,
            entity_id=entity_id,
            parent_entity_id=parent_entity_id,
            ownership_pct=Decimal(pct),
            effective_from=DEMO_DATE,
        )
    )
    return True


def _ownership(
    session: Session,
    shareholder: Shareholder,
    entity: Company,
    direct_pct: str,
    control_pct: str,
) -> bool:
    existing = session.scalars(
        select(Ownership).where(
            Ownership.shareholder_id == shareholder.id,
            Ownership.entity_id == entity.id,
            Ownership.effective_from == DEMO_DATE,
        )
    ).first()
    if existing is not None:
        return False
    session.add(
        Ownership(
            shareholder_id=shareholder.id,
            entity_id=entity.id,
            direct_pct=Decimal(direct_pct),
            effective_pct=Decimal(direct_pct),
            control_pct=Decimal(control_pct),
            has_control=False,
            effective_from=DEMO_DATE,
        )
    )
    return True


def _master_data(session: Session, company: Company) -> None:
    """A few rows so the other modules are not empty after a fresh install."""
    if session.scalars(select(Partner).where(Partner.code == "DEMO-CUST")).first() is None:
        session.add(
            Partner(
                code="DEMO-CUST",
                name="Customer Demo",
                is_customer=True,
                payment_term_days=30,
                credit_limit=Decimal("10000000.0000"),
            )
        )
    if session.scalars(select(Partner).where(Partner.code == "DEMO-VEND")).first() is None:
        session.add(
            Partner(
                code="DEMO-VEND",
                name="Vendor Demo",
                is_vendor=True,
                payment_term_days=14,
            )
        )
    if session.scalars(select(Product).where(Product.sku == "DEMO-SKU-1")).first() is None:
        session.add(
            Product(
                sku="DEMO-SKU-1",
                name="Produk Demo",
                standard_cost=Decimal("1000.0000"),
            )
        )
    existing_warehouse = session.scalars(
        select(Warehouse).where(
            Warehouse.code == "DEMO-WH", Warehouse.company_id == company.id
        )
    ).first()
    if existing_warehouse is None:
        session.add(
            Warehouse(code="DEMO-WH", name="Gudang Demo", company_id=company.id)
        )


# ----------------------------------------------------------------------
# Entry point
# ----------------------------------------------------------------------
def seed() -> dict:
    """Create the demo data and return what was inserted."""
    counters = {"groups": 0, "memberships": 0, "ownerships": 0}
    with get_db_session() as session:
        companies = {
            code: _company(session, code, name, currency)
            for code, name, currency in COMPANIES
        }
        alpha = companies["DEMO-A"]
        beta = companies["DEMO-B"]
        gamma = companies["DEMO-C"]

        group = _group(
            session, "GRP-SEJAHTERA", "Grup Sejahtera", GroupType.LEGAL, alpha.id
        )
        _group(
            session, "GRP-MANAJERIAL", "Grup Manajerial", GroupType.MANAGERIAL, None
        )
        counters["groups"] = 2

        counters["memberships"] += _membership(session, group, alpha.id, None, "100")
        counters["memberships"] += _membership(session, group, beta.id, alpha.id, "80")
        counters["memberships"] += _membership(session, group, gamma.id, beta.id, "100")

        holder_alpha = _entity_shareholder(session, alpha)
        holder_beta = _entity_shareholder(session, beta)
        public = _individual_shareholder(session, "Publik (NCI)")

        counters["ownerships"] += _ownership(session, holder_alpha, beta, "80", "80")
        counters["ownerships"] += _ownership(session, public, beta, "20", "20")
        counters["ownerships"] += _ownership(session, holder_beta, gamma, "100", "100")

        _master_data(session, alpha)
    return counters


def main() -> None:
    counters = seed()
    print("Seeder grup selesai (idempotent, aman dijalankan berulang).")
    print(f"  grup baru        : {counters['groups']} (2 grup demo, sisanya sudah ada)")
    print(f"  anggota baru     : {counters['memberships']}")
    print(f"  ownership baru   : {counters['ownerships']}")
    print("Buka menu Group & Consolidation -> Grup & Kepemilikan, lalu")
    print("pilih GRP-SEJAHTERA dan tekan 'Hitung Ulang' untuk melihat hasilnya.")


if __name__ == "__main__":
    main()


