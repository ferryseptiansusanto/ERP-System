"""Record the transaction currency and its functional-currency value.

Tahap 5 — ``21-multi-currency.md`` rule 3: every transaction stores ``currency``
and the amount both in that currency (``total_amount``) and converted to the
entity's functional currency at the transaction date (``amount_in_base_ccy``),
together with the rate used (``exchange_rate``).

The two AR/AP documents receive the four columns:

* ``customer_invoices`` / ``vendor_bills`` — the document total is the sum of
  its lines, so the base-currency value never needs to be recalculated from
  lines that may change later.

Existing rows are backfilled in place: the document currency becomes the
company's functional currency (``companies.currency_code``, with ``IDR`` as the
fallback for rows without a company), the total is summed from the lines, the
rate is ``1`` and the base amount equals the total. The columns then become
``NOT NULL`` and the CHECK guards are added, so a legacy database upgrades
without manual data entry.

Revision ID: 0007_document_currency
Revises: 0006_multi_currency_intercompany
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "0007_document_currency"
down_revision: Union[str, Sequence[str], None] = "0006_multi_currency_intercompany"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # ------------------------------------------------------------------
    # customer_invoices (Accounts Receivable)
    # ------------------------------------------------------------------
    op.add_column(
        "customer_invoices",
        sa.Column("currency", sa.String(length=3), nullable=True),
    )
    op.add_column(
        "customer_invoices",
        sa.Column("exchange_rate", sa.Numeric(precision=18, scale=6), nullable=True),
    )
    op.add_column(
        "customer_invoices",
        sa.Column("total_amount", sa.Numeric(precision=18, scale=4), nullable=True),
    )
    op.add_column(
        "customer_invoices",
        sa.Column(
            "amount_in_base_ccy", sa.Numeric(precision=18, scale=4), nullable=True
        ),
    )

    # Legacy invoices are denominated in their company's functional currency.
    # Only a valid 3-letter ISO code is copied; anything else falls back to IDR
    # so the NOT NULL + length guard below can always be enforced.
    op.execute(
        sa.text(
            "UPDATE customer_invoices AS d "
            "SET currency = CASE "
            "WHEN char_length(btrim(c.currency_code)) = 3 "
            "THEN upper(btrim(c.currency_code)) ELSE :fallback END "
            "FROM companies AS c "
            "WHERE c.id = d.company_id AND d.currency IS NULL"
        ).bindparams(fallback="IDR")
    )
    op.execute(
        sa.text(
            "UPDATE customer_invoices SET currency = :fallback "
            "WHERE currency IS NULL"
        ).bindparams(fallback="IDR")
    )
    op.execute(
        sa.text(
            "UPDATE customer_invoices AS d SET total_amount = COALESCE(("
            "SELECT SUM(l.quantity * l.unit_price) "
            "FROM customer_invoice_lines AS l "
            "WHERE l.customer_invoice_id = d.id), 0)"
        )
    )
    op.execute(
        sa.text(
            "UPDATE customer_invoices "
            "SET exchange_rate = 1, amount_in_base_ccy = total_amount"
        )
    )
    op.alter_column(
        "customer_invoices",
        "currency",
        existing_type=sa.String(length=3),
        nullable=False,
    )
    op.alter_column(
        "customer_invoices",
        "exchange_rate",
        existing_type=sa.Numeric(precision=18, scale=6),
        nullable=False,
    )
    op.alter_column(
        "customer_invoices",
        "total_amount",
        existing_type=sa.Numeric(precision=18, scale=4),
        nullable=False,
    )
    op.alter_column(
        "customer_invoices",
        "amount_in_base_ccy",
        existing_type=sa.Numeric(precision=18, scale=4),
        nullable=False,
    )
    op.create_check_constraint(
        "ck_customer_invoice_currency_code",
        "customer_invoices",
        "char_length(currency) = 3",
    )
    op.create_check_constraint(
        "ck_customer_invoice_exchange_rate",
        "customer_invoices",
        "exchange_rate > 0",
    )
    op.create_check_constraint(
        "ck_customer_invoice_amounts",
        "customer_invoices",
        "total_amount >= 0 AND amount_in_base_ccy >= 0",
    )

    # ------------------------------------------------------------------
    # vendor_bills (Accounts Payable)
    # ------------------------------------------------------------------
    op.add_column(
        "vendor_bills", sa.Column("currency", sa.String(length=3), nullable=True)
    )
    op.add_column(
        "vendor_bills",
        sa.Column("exchange_rate", sa.Numeric(precision=18, scale=6), nullable=True),
    )
    op.add_column(
        "vendor_bills",
        sa.Column("total_amount", sa.Numeric(precision=18, scale=4), nullable=True),
    )
    op.add_column(
        "vendor_bills",
        sa.Column(
            "amount_in_base_ccy", sa.Numeric(precision=18, scale=4), nullable=True
        ),
    )

    # Legacy bills are denominated in their company's functional currency.
    # Only a valid 3-letter ISO code is copied; anything else falls back to IDR
    # so the NOT NULL + length guard below can always be enforced.
    op.execute(
        sa.text(
            "UPDATE vendor_bills AS d "
            "SET currency = CASE "
            "WHEN char_length(btrim(c.currency_code)) = 3 "
            "THEN upper(btrim(c.currency_code)) ELSE :fallback END "
            "FROM companies AS c "
            "WHERE c.id = d.company_id AND d.currency IS NULL"
        ).bindparams(fallback="IDR")
    )
    op.execute(
        sa.text(
            "UPDATE vendor_bills SET currency = :fallback WHERE currency IS NULL"
        ).bindparams(fallback="IDR")
    )
    op.execute(
        sa.text(
            "UPDATE vendor_bills AS d SET total_amount = COALESCE(("
            "SELECT SUM(l.quantity * l.unit_price) "
            "FROM vendor_bill_lines AS l "
            "WHERE l.vendor_bill_id = d.id), 0)"
        )
    )
    op.execute(
        sa.text(
            "UPDATE vendor_bills "
            "SET exchange_rate = 1, amount_in_base_ccy = total_amount"
        )
    )
    op.alter_column(
        "vendor_bills",
        "currency",
        existing_type=sa.String(length=3),
        nullable=False,
    )
    op.alter_column(
        "vendor_bills",
        "exchange_rate",
        existing_type=sa.Numeric(precision=18, scale=6),
        nullable=False,
    )
    op.alter_column(
        "vendor_bills",
        "total_amount",
        existing_type=sa.Numeric(precision=18, scale=4),
        nullable=False,
    )
    op.alter_column(
        "vendor_bills",
        "amount_in_base_ccy",
        existing_type=sa.Numeric(precision=18, scale=4),
        nullable=False,
    )
    op.create_check_constraint(
        "ck_vendor_bill_currency_code",
        "vendor_bills",
        "char_length(currency) = 3",
    )
    op.create_check_constraint(
        "ck_vendor_bill_exchange_rate",
        "vendor_bills",
        "exchange_rate > 0",
    )
    op.create_check_constraint(
        "ck_vendor_bill_amounts",
        "vendor_bills",
        "total_amount >= 0 AND amount_in_base_ccy >= 0",
    )


def downgrade() -> None:
    # The two tables are independent; vendor_bills is reverted first so the
    # downgrade reads in the reverse order of upgrade().
    op.drop_constraint("ck_vendor_bill_amounts", "vendor_bills", type_="check")
    op.drop_constraint("ck_vendor_bill_exchange_rate", "vendor_bills", type_="check")
    op.drop_constraint("ck_vendor_bill_currency_code", "vendor_bills", type_="check")
    op.drop_column("vendor_bills", "amount_in_base_ccy")
    op.drop_column("vendor_bills", "total_amount")
    op.drop_column("vendor_bills", "exchange_rate")
    op.drop_column("vendor_bills", "currency")

    op.drop_constraint(
        "ck_customer_invoice_amounts", "customer_invoices", type_="check"
    )
    op.drop_constraint(
        "ck_customer_invoice_exchange_rate", "customer_invoices", type_="check"
    )
    op.drop_constraint(
        "ck_customer_invoice_currency_code", "customer_invoices", type_="check"
    )
    op.drop_column("customer_invoices", "amount_in_base_ccy")
    op.drop_column("customer_invoices", "total_amount")
    op.drop_column("customer_invoices", "exchange_rate")
    op.drop_column("customer_invoices", "currency")

