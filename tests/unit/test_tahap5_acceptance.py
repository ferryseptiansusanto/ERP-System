"""Tahap 5 acceptance tests — the four completion criteria from the roadmap.

1. **Translation uses three rate families** — ``CLOSING`` for the balance sheet,
   ``AVERAGE`` for profit and loss, ``HISTORICAL`` for equity.
2. **The translation difference lands in equity** as a separate reserve, never in
   profit and loss; equity including the reserve balances the sheet.
3. **An intercompany difference blocks consolidation** — the reconciliation gate
   raises, and no elimination plan is produced.
4. **A reconciled pair is eliminated automatically** — the plan carries the
   amount, kind, and transaction ids, and dividend pairs stay distinguishable.

Pure tests: no database connection. The calculation layers of
:mod:`modules.consolidation.translation_service` and
:mod:`modules.intercompany.intercompany_service` are fed snapshots, exactly like
the more exhaustive suites next to this file.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from uuid import UUID

import pytest

from model.base import AccountType
from modules.consolidation import translation_service as ts
from modules.intercompany import intercompany_service as svc

GROUP = UUID(int=100)
A, B = UUID(int=1), UUID(int=2)
DAY = date(2026, 3, 10)
PERIOD = "2026-03"

#: USD -> IDR rates where every family is distinguishable.
RATES = ts.RateSet(
    closing=Decimal("2"),
    average=Decimal("1.8"),
    historical=Decimal("1.5"),
)


# ----------------------------------------------------------------------
# Helpers
# ----------------------------------------------------------------------
def _balance(code: str, account_type: AccountType, amount: str):
    return ts.AccountBalance(
        account_code=code,
        account_name=code,
        account_type=account_type,
        balance=Decimal(amount),
    )


def _entity_translation() -> ts.TranslationResult:
    """Assets 1 000, liabilities 400, equity 500, revenue 200, expense 100."""
    return ts.translate_account_balances(
        [
            _balance("1100", AccountType.ASSET, "1000"),
            _balance("2100", AccountType.LIABILITY, "400"),
            _balance("3100", AccountType.EQUITY, "500"),
            _balance("4100", AccountType.REVENUE, "200"),
            _balance("5100", AccountType.EXPENSE, "100"),
        ],
        RATES,
        entity_currency="USD",
        reporting_currency="IDR",
        period=PERIOD,
    )


def _entry(
    number: int,
    from_entity: UUID,
    to_entity: UUID,
    amount: str,
    *,
    doc_type: str = "INVOICE",
) -> svc.IntercompanyEntry:
    return svc.IntercompanyEntry(
        id=UUID(int=number),
        group_id=GROUP,
        from_entity_id=from_entity,
        to_entity_id=to_entity,
        transaction_date=DAY,
        doc_type=doc_type,
        doc_number=f"DOC-{number}",
        amount=Decimal(amount),
        currency="IDR",
        amount_in_group_ccy=Decimal(amount),
    )


def _report(entries):
    return svc.build_reconciliation(GROUP, entries, as_of_date=DAY)


# ----------------------------------------------------------------------
# Criterion 1 — CLOSING / AVERAGE / HISTORICAL
# ----------------------------------------------------------------------
def test_translation_uses_the_three_rate_families() -> None:
    """Each account family is translated with its own rate."""
    result = _entity_translation()

    # Balance sheet at the closing rate (x 2).
    assert result.balance_sheet["1100"] == Decimal("2000.0000")
    assert result.balance_sheet["2100"] == Decimal("800.0000")
    # Equity at the historical rate (x 1.5).
    assert result.equity["3100"] == Decimal("750.0000")
    # Profit and loss at the average rate (x 1.8).
    assert result.income_statement["4100"] == Decimal("360.0000")
    assert result.income_statement["5100"] == Decimal("180.0000")

    # The three families really are distinct values in this scenario.
    assert RATES.closing != RATES.average != RATES.historical
    assert result.rates.as_dict() == {
        "CLOSING": Decimal("2"),
        "AVERAGE": Decimal("1.8"),
        "HISTORICAL": Decimal("1.5"),
    }


# ----------------------------------------------------------------------
# Criterion 2 — the difference lands in equity, not P&L
# ----------------------------------------------------------------------
def test_translation_reserve_lands_in_equity() -> None:
    """2 000 assets - 800 liabilities - 750 equity = 450 reserve."""
    result = _entity_translation()

    assert result.translation_reserve == Decimal("450.0000")
    assert result.total_equity_with_reserve == Decimal("1200.0000")
    assert result.balance_difference == ts.ZERO

    # It is a separate equity component: profit and loss never sees it.
    assert ts.TRANSLATION_RESERVE_ACCOUNT not in result.income_statement
    assert result.net_income == Decimal("180.0000")


def test_reserve_is_presented_as_an_equity_line_in_the_group_report() -> None:
    """The consolidated equity section carries the reserve as its own line."""
    member = ts.EntityTranslation(
        entity_id=A,
        entity_code="USD-CO",
        entity_name="PT USD",
        entity_currency="USD",
        result=_entity_translation(),
    )
    group = ts.aggregate_translations(GROUP, "IDR", PERIOD, [member])

    assert group.equity_section[ts.TRANSLATION_RESERVE_ACCOUNT] == Decimal(
        "450.0000"
    )
    assert group.total_equity_with_reserve == Decimal("1200.0000")
    assert group.balance_difference == ts.ZERO
    assert group.net_income == Decimal("180.0000")


# ----------------------------------------------------------------------
# Criterion 3 — a difference blocks consolidation
# ----------------------------------------------------------------------
def test_unbalanced_pair_blocks_consolidation() -> None:
    """1 000 receivable vs 900 payable blocks the consolidation and elimination."""
    entries = [_entry(1, A, B, "1000"), _entry(2, B, A, "900")]
    report = _report(entries)

    assert report.is_reconciled is False
    assert report.difference_total == Decimal("100.0000")

    with pytest.raises(ValueError, match="Konsolidasi diblokir") as raised:
        report.assert_reconciled({A: "PT Alpha", B: "PT Beta"})
    message = str(raised.value)
    assert "PT Alpha" in message and "PT Beta" in message
    assert "100.0000" in message

    # While the gate is closed no elimination plan is produced at all.
    with pytest.raises(ValueError, match="belum seimbang"):
        svc.build_elimination_plan(report, entries)


# ----------------------------------------------------------------------
# Criterion 4 — automatic elimination
# ----------------------------------------------------------------------
def test_reconciled_pair_is_eliminated_automatically() -> None:
    """A balanced pair produces one elimination entry with both transaction ids."""
    entries = [_entry(1, A, B, "1000"), _entry(2, B, A, "1000")]
    report = _report(entries)
    assert report.is_reconciled is True

    plan = svc.build_elimination_plan(report, entries)

    assert plan.is_empty is False
    assert len(plan.entries) == 1
    entry = plan.entries[0]
    assert (entry.first_entity_id, entry.second_entity_id) == (A, B)
    assert entry.kind == svc.KIND_BALANCE
    assert entry.amount == Decimal("1000.0000")
    assert entry.doc_types == ("INVOICE",)
    assert plan.total_amount == Decimal("1000.0000")
    assert plan.balance_amount == Decimal("1000.0000")
    assert plan.dividend_amount == Decimal("0.0000")
    assert set(plan.transaction_ids) == {UUID(int=1), UUID(int=2)}


def test_dividend_pair_is_eliminated_as_a_dividend() -> None:
    """Dividend pairs stay distinguishable from ordinary balances."""
    entries = [
        _entry(1, A, B, "500", doc_type="DIVIDEND"),
        _entry(2, B, A, "500", doc_type="DIVIDEND"),
    ]
    plan = svc.build_elimination_plan(_report(entries), entries)

    assert plan.entries[0].kind == svc.KIND_DIVIDEND
    assert plan.dividend_amount == Decimal("500.0000")
    assert plan.balance_amount == ts.ZERO

