"""Unit tests for consolidated (group-level) translation.

Pure tests: no database connection. Two already-translated member results are
aggregated with :func:`~modules.consolidation.translation_service.aggregate_translations`
and the test asserts the rule from ``21-multi-currency.md`` / ``24-ownership-consolidation.md``:

* each member keeps its own closing/average/historical rates,
* aggregated balances are the sum of the translated members,
* the difference between assets, liabilities, and equity is the **translation
  reserve**, and it is presented inside equity — never in profit and loss.

Entity A (USD) is translated at closing 2, average 1.8, historical 1.5; entity B
(IDR) is translated with rate 1. The group reports in IDR.
"""

from __future__ import annotations

from decimal import Decimal
from uuid import UUID

from model.base import AccountType
from modules.consolidation import translation_service as ts

GROUP = UUID(int=999)
A, B = UUID(int=1), UUID(int=2)
PERIOD = "2026-03"

#: USD -> IDR rates where every family is distinguishable.
USD_RATES = ts.RateSet(
    closing=Decimal("2"),
    average=Decimal("1.8"),
    historical=Decimal("1.5"),
)


def _translate(currency: str, balances, rates: ts.RateSet):
    return ts.translate_account_balances(
        [
            ts.AccountBalance(
                account_code=code,
                account_name=code,
                account_type=account_type,
                balance=Decimal(amount),
            )
            for code, account_type, amount in balances
        ],
        rates,
        entity_currency=currency,
        reporting_currency="IDR",
        period=PERIOD,
    )


def _member(entity_id: UUID, code: str, currency: str, result):
    return ts.EntityTranslation(
        entity_id=entity_id,
        entity_code=code,
        entity_name=f"PT {code}",
        entity_currency=currency,
        result=result,
    )


def _usd_member():
    """Assets 1 000, liabilities 400, equity 500, revenue 200, expense 100."""
    return _member(
        A,
        "USD-CO",
        "USD",
        _translate(
            "USD",
            [
                ("1100", AccountType.ASSET, "1000"),
                ("2100", AccountType.LIABILITY, "400"),
                ("3100", AccountType.EQUITY, "500"),
                ("4100", AccountType.REVENUE, "200"),
                ("5100", AccountType.EXPENSE, "100"),
            ],
            USD_RATES,
        ),
    )


def _idr_member():
    """Assets 500, liabilities 100, equity 400; already in the group currency."""
    return _member(
        B,
        "IDR-CO",
        "IDR",
        _translate(
            "IDR",
            [
                ("1100", AccountType.ASSET, "500"),
                ("2100", AccountType.LIABILITY, "100"),
                ("3100", AccountType.EQUITY, "400"),
            ],
            ts.RateSet(),
        ),
    )


def _group(members):
    return ts.aggregate_translations(GROUP, "IDR", PERIOD, members)


# ----------------------------------------------------------------------
# Happy path
# ----------------------------------------------------------------------
def test_group_aggregates_the_translated_members() -> None:
    """Accounts with the same code across entities are summed."""
    group = _group([_usd_member(), _idr_member()])

    assert group.member_count == 2
    assert group.group_id == GROUP
    assert group.reporting_currency == "IDR"
    assert group.period == PERIOD

    assert group.balance_sheet["1100"] == Decimal("2500.0000")
    assert group.balance_sheet["2100"] == Decimal("900.0000")
    assert group.equity["3100"] == Decimal("1150.0000")
    assert group.income_statement["4100"] == Decimal("360.0000")
    assert group.income_statement["5100"] == Decimal("180.0000")

    assert group.total_assets == Decimal("2500.0000")
    assert group.total_liabilities == Decimal("900.0000")
    assert group.total_equity == Decimal("1150.0000")
    assert group.total_revenue == Decimal("360.0000")
    assert group.total_expense == Decimal("180.0000")
    assert group.net_income == Decimal("180.0000")


def test_translation_reserve_is_computed_from_the_aggregated_totals() -> None:
    """2 500 assets - 900 liabilities - 1 150 equity = 450 reserve."""
    group = _group([_usd_member(), _idr_member()])
    assert group.translation_reserve == Decimal("450.0000")
    assert group.translation_reserve == ts.calculate_translation_reserve(
        group.total_assets, group.total_liabilities, group.total_equity
    )
    # Equals the sum of the per-entity reserves (translation is linear here).
    assert group.translation_reserve == sum(
        member.translation_reserve for member in group.members
    )


def test_reserve_is_presented_inside_equity_and_balances_the_sheet() -> None:
    """Equity accounts + reserve make assets - liabilities - equity zero."""
    group = _group([_usd_member(), _idr_member()])

    assert group.total_equity_with_reserve == Decimal("1600.0000")
    assert group.balance_difference == ts.ZERO
    section = group.equity_section
    assert section["3100"] == Decimal("1150.0000")
    assert section[ts.TRANSLATION_RESERVE_ACCOUNT] == Decimal("450.0000")
    # The reserve never leaks into profit and loss.
    assert ts.TRANSLATION_RESERVE_ACCOUNT not in group.income_statement
    assert group.net_income == Decimal("180.0000")


def test_equity_section_does_not_mutate_the_result() -> None:
    """Rendering the report twice must not duplicate the reserve line."""
    group = _group([_usd_member()])
    first = group.equity_section
    second = group.equity_section
    assert first == second
    assert ts.TRANSLATION_RESERVE_ACCOUNT not in group.equity


def test_members_are_addressable_by_entity() -> None:
    group = _group([_usd_member(), _idr_member()])
    usd = group.member(A)
    assert usd is not None
    assert usd.entity_code == "USD-CO"
    assert usd.entity_currency == "USD"
    assert usd.result.rates.closing == Decimal("2")
    assert group.member(UUID(int=77)) is None


# ----------------------------------------------------------------------
# Edge cases
# ----------------------------------------------------------------------
def test_empty_group_aggregates_to_zero() -> None:
    """Nothing to consolidate is a zero report, not an error."""
    group = _group([])
    assert group.member_count == 0
    assert group.balance_sheet == {}
    assert group.income_statement == {}
    assert group.equity == {}
    assert group.translation_reserve == ts.ZERO
    assert group.total_equity_with_reserve == ts.ZERO
    assert group.balance_difference == ts.ZERO
    assert group.equity_section == {ts.TRANSLATION_RESERVE_ACCOUNT: ts.ZERO}


def test_a_negative_reserve_is_presented_as_a_negative_equity_line() -> None:
    """A stronger reporting currency can produce a debit translation reserve."""
    member = _member(
        A,
        "USD-CO",
        "USD",
        _translate(
            "USD",
            [
                ("1100", AccountType.ASSET, "100"),
                ("2100", AccountType.LIABILITY, "80"),
                ("3100", AccountType.EQUITY, "30"),
            ],
            ts.RateSet(
                closing=Decimal("2"),
                average=Decimal("2"),
                historical=Decimal("2.5"),
            ),
        ),
    )
    group = _group([member])
    assert group.total_assets == Decimal("200.0000")
    assert group.total_liabilities == Decimal("160.0000")
    assert group.total_equity == Decimal("75.0000")
    assert group.translation_reserve == Decimal("-35.0000")
    assert group.total_equity_with_reserve == Decimal("40.0000")
    assert group.balance_difference == ts.ZERO


def test_same_currency_group_needs_no_reserve() -> None:
    """When every member reports in the group currency the reserve is zero."""
    group = _group([_idr_member()])
    assert group.total_assets == Decimal("500.0000")
    assert group.total_liabilities == Decimal("100.0000")
    assert group.total_equity == Decimal("400.0000")
    assert group.translation_reserve == ts.ZERO
    assert sum(
        (member.translation_reserve for member in group.members), ts.ZERO
    ) == ts.ZERO


def test_all_aggregated_amounts_are_decimal() -> None:
    """No step of the aggregation converts money to ``float``."""
    group = _group([_usd_member(), _idr_member()])
    values = [
        *group.balance_sheet.values(),
        *group.income_statement.values(),
        *group.equity.values(),
        group.total_assets,
        group.total_liabilities,
        group.total_equity,
        group.total_revenue,
        group.total_expense,
        group.translation_reserve,
    ]
    assert all(isinstance(value, Decimal) for value in values)


