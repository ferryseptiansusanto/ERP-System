"""Integration tests for document currency recording (AR/AP documents).

The disposable database comes from ``tests/integration/conftest.py``; each test
runs inside a transaction that is rolled back, so nothing survives the run.

What is covered here (and cannot be covered by the pure unit tests):

* creating a USD invoice stores the currency, the rate of the invoice date, the
  total in USD, and the same total in the company's functional currency,
* an IDR document needs no rate row and is stored with rate ``1``,
* a missing rate or an invalid currency blocks the document before it is
  written,
* the vendor bill follows the same contract,
* PostgreSQL enforces the ``exchange_rate > 0`` guard.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from core.access_scope import AccessScope
from model.base import DocumentStatus, TranslationType
from model.company import Branch, Company
from model.consolidation import ExchangeRate
from model.master_data import Partner, Product
from model.purchasing import VendorBill
from model.sales import CustomerInvoice

DAY = date(2026, 3, 10)


# ----------------------------------------------------------------------
# Helpers
# ----------------------------------------------------------------------
def _company(session, code: str = "DOC-CO", currency: str = "IDR") -> Company:
    company = Company(code=code, name=f"PT {code}", currency_code=currency)
    session.add(company)
    session.flush()
    return company


def _branch(session, company: Company, code: str = "DOC-B1") -> Branch:
    branch = Branch(company_id=company.id, code=code, name="Cabang Dokumen")
    session.add(branch)
    session.flush()
    return branch


def _partner(
    session,
    code: str = "DOC-CUST",
    *,
    is_customer: bool = True,
    is_vendor: bool = False,
) -> Partner:
    partner = Partner(
        code=code,
        name=f"Mitra {code}",
        is_customer=is_customer,
        is_vendor=is_vendor,
    )
    session.add(partner)
    session.flush()
    return partner


def _product(session, sku: str = "DOC-P1") -> Product:
    product = Product(sku=sku, name=f"Produk {sku}")
    session.add(product)
    session.flush()
    return product


def _rate(
    session,
    rate_date: date = DAY,
    rate: str = "15500",
    from_currency: str = "USD",
    to_currency: str = "IDR",
) -> ExchangeRate:
    row = ExchangeRate(
        from_currency=from_currency,
        to_currency=to_currency,
        rate=Decimal(rate),
        rate_date=rate_date,
        rate_type=TranslationType.CLOSING,
    )
    session.add(row)
    session.flush()
    return row


def _rows(factory, model) -> list:
    """Read rows in a fresh session so a commit elsewhere is visible."""
    probe = factory()
    try:
        return list(probe.scalars(select(model)).all())
    finally:
        probe.close()


def _invoice_scope(company: Company, branch: Branch) -> AccessScope:
    return AccessScope.for_branch(company.id, branch.id)


# ----------------------------------------------------------------------
# Customer invoice
# ----------------------------------------------------------------------
def test_invoice_records_currency_and_functional_value(
    patched_invoice_logic,
) -> None:
    """A USD invoice stores its USD total and the IDR value at its date."""
    logic, session, factory = patched_invoice_logic
    company = _company(session)
    branch = _branch(session, company)
    customer = _partner(session)
    product = _product(session)
    _rate(session, DAY)

    logic.scope = _invoice_scope(company, branch)
    logic.refresh()
    assert logic.state.error_message == "", logic.state.error_message
    assert logic.state.functional_currency == "IDR"

    logic.create_invoice(
        code="INV-USD",
        invoice_date="2026-03-10",
        due_date="",
        customer_id=customer.id,
        note="",
        lines=[(product.id, "", "2", "100")],
        currency="USD",
    )
    assert logic.state.error_message == "", logic.state.error_message

    invoice = _rows(factory, CustomerInvoice)[0]
    assert invoice.currency == "USD"
    assert invoice.exchange_rate == Decimal("15500.000000")
    assert invoice.total_amount == Decimal("200.0000")
    assert invoice.amount_in_base_ccy == Decimal("3100000.0000")
    assert invoice.company_id == company.id
    assert invoice.branch_id == branch.id

    snapshot = logic.state.invoices[0]
    assert snapshot.currency == "USD"
    assert snapshot.total_amount == Decimal("200.0000")
    assert snapshot.amount_in_base_ccy == Decimal("3100000.0000")


def test_invoice_defaults_to_the_functional_currency(
    patched_invoice_logic,
) -> None:
    """With no currency supplied the company currency is used, rate 1."""
    logic, session, factory = patched_invoice_logic
    company = _company(session)
    branch = _branch(session, company)
    customer = _partner(session)
    product = _product(session)

    logic.scope = _invoice_scope(company, branch)
    logic.refresh()
    logic.create_invoice(
        code="INV-IDR",
        invoice_date="2026-03-10",
        due_date="",
        customer_id=customer.id,
        note="",
        lines=[(product.id, "", "1", "500")],
        currency="",
    )
    assert logic.state.error_message == "", logic.state.error_message

    invoice = _rows(factory, CustomerInvoice)[0]
    assert invoice.currency == "IDR"
    assert invoice.exchange_rate == Decimal("1.000000")
    assert invoice.total_amount == Decimal("500.0000")
    assert invoice.amount_in_base_ccy == Decimal("500.0000")


def test_invoice_without_a_rate_is_rejected(patched_invoice_logic) -> None:
    """A foreign currency never borrows a rate from another date."""
    logic, session, factory = patched_invoice_logic
    company = _company(session)
    branch = _branch(session, company)
    customer = _partner(session)
    product = _product(session)

    logic.scope = _invoice_scope(company, branch)
    logic.refresh()
    logic.create_invoice(
        code="INV-NORATE",
        invoice_date="2026-03-10",
        due_date="",
        customer_id=customer.id,
        note="",
        lines=[(product.id, "", "1", "100")],
        currency="USD",
    )
    assert "belum tersedia" in logic.state.error_message
    assert _rows(factory, CustomerInvoice) == []


def test_invoice_rejects_invalid_currency_and_negative_total(
    patched_invoice_logic,
) -> None:
    """Bad input is reported through the state and no row is written."""
    logic, session, factory = patched_invoice_logic
    company = _company(session)
    branch = _branch(session, company)
    customer = _partner(session)
    product = _product(session)

    logic.scope = _invoice_scope(company, branch)
    logic.refresh()

    logic.create_invoice(
        code="INV-BADCCY",
        invoice_date="2026-03-10",
        due_date="",
        customer_id=customer.id,
        note="",
        lines=[(product.id, "", "1", "100")],
        currency="US",
    )
    assert "3 huruf" in logic.state.error_message

    logic.create_invoice(
        code="INV-NEG",
        invoice_date="2026-03-10",
        due_date="",
        customer_id=customer.id,
        note="",
        lines=[(product.id, "", "1", "-5")],
        currency="IDR",
    )
    assert "tidak boleh negatif" in logic.state.error_message
    assert _rows(factory, CustomerInvoice) == []


# ----------------------------------------------------------------------
# Vendor bill
# ----------------------------------------------------------------------
def test_vendor_bill_records_currency_and_functional_value(
    patched_vendor_bill_logic,
) -> None:
    """A USD bill stores its USD total and the IDR value at its date."""
    logic, session, factory = patched_vendor_bill_logic
    company = _company(session, code="DOC-VCO")
    branch = _branch(session, company, code="DOC-VB1")
    vendor = _partner(
        session, code="DOC-VEND", is_customer=False, is_vendor=True
    )
    product = _product(session, sku="DOC-VP1")
    _rate(session, DAY)

    logic.scope = AccessScope.for_branch(company.id, branch.id)
    logic.refresh()
    assert logic.state.functional_currency == "IDR"

    logic.create_bill(
        code="BILL-USD",
        bill_date="2026-03-10",
        due_date="",
        vendor_id=vendor.id,
        note="",
        lines=[(product.id, "", "3", "10")],
        currency="USD",
    )
    assert logic.state.error_message == "", logic.state.error_message

    bill = _rows(factory, VendorBill)[0]
    assert bill.currency == "USD"
    assert bill.exchange_rate == Decimal("15500.000000")
    assert bill.total_amount == Decimal("30.0000")
    assert bill.amount_in_base_ccy == Decimal("465000.0000")

    snapshot = logic.state.bills[0]
    assert snapshot.currency == "USD"
    assert snapshot.amount_in_base_ccy == Decimal("465000.0000")


def test_vendor_bill_defaults_to_the_functional_currency(
    patched_vendor_bill_logic,
) -> None:
    """An IDR bill needs no rate row and stores rate 1."""
    logic, session, factory = patched_vendor_bill_logic
    company = _company(session, code="DOC-VCO2")
    branch = _branch(session, company, code="DOC-VB2")
    vendor = _partner(
        session, code="DOC-VEND2", is_customer=False, is_vendor=True
    )
    product = _product(session, sku="DOC-VP2")

    logic.scope = AccessScope.for_branch(company.id, branch.id)
    logic.refresh()
    logic.create_bill(
        code="BILL-IDR",
        bill_date="2026-03-10",
        due_date="",
        vendor_id=vendor.id,
        note="",
        lines=[(product.id, "", "2", "250")],
        currency="",
    )
    assert logic.state.error_message == "", logic.state.error_message

    bill = _rows(factory, VendorBill)[0]
    assert bill.currency == "IDR"
    assert bill.exchange_rate == Decimal("1.000000")
    assert bill.total_amount == Decimal("500.0000")
    assert bill.amount_in_base_ccy == Decimal("500.0000")


# ----------------------------------------------------------------------
# PostgreSQL guard
# ----------------------------------------------------------------------
def test_database_rejects_a_non_positive_rate(db_session) -> None:
    """The exchange_rate guard is enforced by the database as well."""
    session, _factory = db_session
    company = _company(session, code="DOC-GUARD")
    branch = _branch(session, company, code="DOC-GB1")
    customer = _partner(session, code="DOC-GCUST")
    session.add(
        CustomerInvoice(
            code="INV-ZERO-RATE",
            invoice_date=DAY,
            customer_id=customer.id,
            status=DocumentStatus.DRAFT,
            currency="IDR",
            exchange_rate=Decimal("0"),
            total_amount=Decimal("100"),
            amount_in_base_ccy=Decimal("100"),
            company_id=company.id,
            branch_id=branch.id,
        )
    )
    with pytest.raises(IntegrityError):
        session.flush()
    session.rollback()


