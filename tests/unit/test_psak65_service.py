"""Pure tests for the PSAK 65 NCI, goodwill, and statement engine.

No database connection: the calculation and presentation layers take snapshots
(translation, acquisitions, NCI) and return frozen dataclasses.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from uuid import UUID

import pytest

from model.base import AccountType
from modules.consolidation import psak65_service as psak
from modules.consolidation import translation_service as ts
from modules.intercompany import intercompany_service as ic

GROUP = UUID(int=900)
ENTITY = UUID(int=901)
ACQUISITION = UUID(int=902)
ACQUIRER = UUID(int=903)
ACQUIRED = UUID(int=904)
PERIOD = "2026-03"


# ----------------------------------------------------------------------
# NCI
# ----------------------------------------------------------------------
def test_nci_is_the_complement_of_effective_ownership() -> None:
    """80 % ownership leaves 20 % for the non-controlling interest."""
    amounts = psak.calculate_nci_amounts(
        Decimal("80"), Decimal("1000"), Decimal("5000")
    )

    assert amounts.effective_pct == Decimal("80.000")
    assert amounts.nci_pct == Decimal("20.000")
    assert amounts.nci_profit_share == Decimal("200.0000")
    assert amounts.nci_equity_share == Decimal("1000.0000")


def test_wholly_owned_entity_has_no_nci() -> None:
    """100 % ownership produces zero shares."""
    amounts = psak.calculate_nci_amounts(
        Decimal("100"), Decimal("1000"), Decimal("5000")
    )

    assert amounts.nci_pct == Decimal("0.000")
    assert amounts.nci_profit_share == Decimal("0.0000")
    assert amounts.nci_equity_share == Decimal("0.0000")


def test_period_must_be_strict_yyyy_mm() -> None:
    """A lenient ``2026-3`` would create a second closing key."""
    assert psak.validate_period(" 2026-03 ") == "2026-03"
    with pytest.raises(ValueError, match="YYYY-MM"):
        psak.validate_period("2026-3")


@pytest.mark.parametrize("effective", ["-1", "101"])
def test_nci_rejects_an_impossible_percentage(effective: str) -> None:
    """An effective percentage outside 0-100 is a data error."""
    with pytest.raises(ValueError, match="0-100"):
        psak.calculate_nci_amounts(
            Decimal(effective), Decimal("100"), Decimal("100")
        )


# ----------------------------------------------------------------------
# Goodwill
# ----------------------------------------------------------------------
def test_goodwill_matches_the_psak_example() -> None:
    """1 000 price, 800 fair value, 80 % -> 360 goodwill."""
    amounts = psak.calculate_goodwill_amounts(
        Decimal("1000"), Decimal("800"), Decimal("80")
    )

    assert amounts.goodwill_amount == Decimal("360.0000")
    assert amounts.bargain_gain == Decimal("0.0000")
    assert amounts.is_bargain_purchase is False


def test_a_cheap_acquisition_is_a_bargain_gain() -> None:
    """500 price vs 640 acquired share -> 140 bargain gain, no goodwill."""
    amounts = psak.calculate_goodwill_amounts(
        Decimal("500"), Decimal("800"), Decimal("80")
    )

    assert amounts.goodwill_amount == Decimal("0.0000")
    assert amounts.bargain_gain == Decimal("140.0000")
    assert amounts.is_bargain_purchase is True


@pytest.mark.parametrize(
    ("price", "net_assets", "pct"),
    [
        ("-1", "800", "80"),
        ("1000", "-1", "80"),
        ("1000", "800", "0"),
        ("1000", "800", "101"),
    ],
)
def test_goodwill_rejects_invalid_input(
    price: str, net_assets: str, pct: str
) -> None:
    """Negative amounts or an impossible percentage are refused."""
    with pytest.raises(ValueError):
        psak.calculate_goodwill_amounts(
            Decimal(price), Decimal(net_assets), Decimal(pct)
        )


# ----------------------------------------------------------------------
# Statement presentation
# ----------------------------------------------------------------------
def _translation() -> ts.GroupTranslation:
    """One member: assets 1 000, liabilities 400, equity 500, profit 100."""
    balances = [
        ts.AccountBalance("1100", "Kas", AccountType.ASSET, Decimal("1000")),
        ts.AccountBalance("2100", "Utang", AccountType.LIABILITY, Decimal("400")),
        ts.AccountBalance("3100", "Modal", AccountType.EQUITY, Decimal("500")),
        ts.AccountBalance("4100", "Pendapatan", AccountType.REVENUE, Decimal("200")),
        ts.AccountBalance("5100", "Beban", AccountType.EXPENSE, Decimal("100")),
    ]
    result = ts.translate_account_balances(
        balances,
        ts.RateSet(),
        entity_currency="IDR",
        reporting_currency="IDR",
        period=PERIOD,
    )
    member = ts.EntityTranslation(
        entity_id=ENTITY,
        entity_code="PSAK-A",
        entity_name="PT PSAK A",
        entity_currency="IDR",
        result=result,
    )
    return ts.aggregate_translations(GROUP, "IDR", PERIOD, [member])


def _nci() -> psak.GroupNci:
    record = psak.NciRecord(
        group_id=GROUP,
        entity_id=ENTITY,
        entity_code="PSAK-A",
        entity_name="PT PSAK A",
        period=PERIOD,
        effective_pct=Decimal("80.000"),
        nci_pct=Decimal("20.000"),
        net_profit=Decimal("100.0000"),
        equity=Decimal("600.0000"),
        nci_profit_share=Decimal("20.0000"),
        nci_equity_share=Decimal("120.0000"),
    )
    return psak.GroupNci(
        group_id=GROUP,
        period=PERIOD,
        members=(record,),
        total_profit_share=Decimal("20.0000"),
        total_equity_share=Decimal("120.0000"),
    )


def _goodwill() -> psak.GroupGoodwill:
    record = psak.GoodwillRecord(
        acquisition_id=ACQUISITION,
        group_id=GROUP,
        acquirer_entity_id=ACQUIRER,
        acquired_entity_id=ACQUIRED,
        acquisition_date=date(2026, 1, 1),
        purchase_price=Decimal("1000.0000"),
        net_assets_fair_value=Decimal("800.0000"),
        ownership_pct=Decimal("80.000"),
        goodwill_amount=Decimal("360.0000"),
        bargain_gain=Decimal("0.0000"),
        accumulated_impairment=Decimal("0.0000"),
        carrying_amount=Decimal("360.0000"),
    )
    return psak.GroupGoodwill(
        group_id=GROUP,
        period=PERIOD,
        records=(record,),
        total_carrying=Decimal("360.0000"),
    )


def _metadata() -> dict:
    return {
        "1100": ("Kas", AccountType.ASSET),
        "2100": ("Utang", AccountType.LIABILITY),
        "3100": ("Modal", AccountType.EQUITY),
        "4100": ("Pendapatan", AccountType.REVENUE),
        "5100": ("Beban", AccountType.EXPENSE),
    }


def test_statement_presents_nci_goodwill_and_elimination() -> None:
    """The statement splits profit/equity and adds goodwill to assets."""
    statement = psak.build_statement_from_components(
        GROUP,
        PERIOD,
        _translation(),
        _nci(),
        _goodwill(),
        ic.EliminationPlan(group_id=GROUP),
        _metadata(),
    )

    balance = statement.balance_sheet
    assert balance.goodwill_amount == Decimal("360.0000")
    assert balance.total_assets == Decimal("1360.0000")
    assert balance.total_liabilities == Decimal("400.0000")
    assert balance.total_equity == Decimal("600.0000")
    assert balance.non_controlling_interest == Decimal("120.0000")
    assert balance.equity_attributable_to_owners == Decimal("480.0000")
    # Goodwill is still waiting for the acquisition elimination journal.
    assert balance.balance_difference == Decimal("360.0000")

    income = statement.income_statement
    assert income.net_income == Decimal("100.0000")
    assert income.net_income_attributable_to_nci == Decimal("20.0000")
    assert income.net_income_attributable_to_owners == Decimal("80.0000")
    assert statement.member_count == 1


def test_statement_without_nci_or_goodwill() -> None:
    """A wholly owned, no-acquisition group keeps the translated totals."""
    statement = psak.build_statement_from_components(
        GROUP,
        PERIOD,
        _translation(),
        psak.GroupNci(group_id=GROUP, period=PERIOD),
        psak.GroupGoodwill(group_id=GROUP, period=PERIOD),
        ic.EliminationPlan(group_id=GROUP),
        _metadata(),
    )

    assert statement.balance_sheet.non_controlling_interest == Decimal(
        "0.0000"
    )
    assert statement.balance_sheet.goodwill_amount == Decimal("0.0000")
    assert statement.balance_sheet.balance_difference == Decimal("0.0000")
    assert statement.income_statement.net_income_attributable_to_nci == Decimal(
        "0.0000"
    )
