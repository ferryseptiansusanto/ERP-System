"""Standalone smoke test for the invoice / vendor-bill views.

Not a pytest test: it proves that the new currency columns and dialog fields can
be constructed with the installed Flet version. ``update()`` raises
``RuntimeError`` for a control that is not attached to a page, which the views
already swallow.
"""
from __future__ import annotations

import sys
from decimal import Decimal
from pathlib import Path
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from modules.purchasing.vendor_bill.vendor_bill_logic import VendorBillLogic
from modules.purchasing.vendor_bill.vendor_bill_state import (
    VendorBillSnapshot,
    VendorBillState,
)
from modules.purchasing.vendor_bill.vendor_bill_view import VendorBillView
from modules.sales.invoice.invoice_logic import InvoiceLogic
from modules.sales.invoice.invoice_state import InvoiceSnapshot, InvoiceState
from modules.sales.invoice.invoice_view import InvoiceView


class DummyPage:
    def __init__(self) -> None:
        self.dialogs = []

    def show_dialog(self, dialog) -> None:
        self.dialogs.append(dialog)

    def pop_dialog(self) -> None:
        if self.dialogs:
            self.dialogs.pop()


def main() -> None:
    page = DummyPage()

    invoice_state = InvoiceState(functional_currency="IDR")
    invoice_state.invoices = [
        InvoiceSnapshot(
            id=uuid4(),
            code="INV-1",
            invoice_date="2026-03-10",
            due_date="",
            customer_name="PT Contoh",
            status="DRAFT",
            note="",
            lines_summary="Produk x 2",
            total_amount=Decimal("200.0000"),
            currency="USD",
            exchange_rate=Decimal("15500.000000"),
            amount_in_base_ccy=Decimal("3100000.0000"),
        )
    ]
    invoice_view = InvoiceView(
        page=page,
        state=invoice_state,
        logic=InvoiceLogic(state=invoice_state, on_change=lambda: None),
    )
    invoice_view.render()
    invoice_view._open_create_dialog()

    bill_state = VendorBillState(functional_currency="IDR")
    bill_state.bills = [
        VendorBillSnapshot(
            id=uuid4(),
            code="BILL-1",
            bill_date="2026-03-10",
            due_date="",
            vendor_name="CV Pemasok",
            status="DRAFT",
            note="",
            lines_summary="Produk x 3",
            total_amount=Decimal("30.0000"),
            currency="USD",
            exchange_rate=Decimal("15500.000000"),
            amount_in_base_ccy=Decimal("465000.0000"),
        )
    ]
    bill_view = VendorBillView(
        page=page,
        state=bill_state,
        logic=VendorBillLogic(state=bill_state, on_change=lambda: None),
    )
    bill_view.render()
    bill_view._open_create_dialog()

    assert len(page.dialogs) == 2, "dialog tidak terbentuk"
    print("document currency view smoke test OK")


if __name__ == "__main__":
    main()
