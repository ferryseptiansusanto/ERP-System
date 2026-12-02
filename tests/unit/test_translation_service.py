"""Unit tests for the multi-currency translation engine (``21-multi-currency.md``).

Pure tests: no database connection. The engine's calculation layer is fed
:class:`~modules.consolidation.translation_service.AccountBalance` snapshots and
a :class:`~modules.consolidation.translation_service.RateSet`, so the three rate
families, the translation reserve, and the ``Decimal`` rounding can be verified
without PostgreSQL.

Scenarios come straight from the rule:

* the balance sheet uses the closing rate,
* profit and loss uses the average rate,
* equity uses the historical rate,
* the difference goes to a separate equity reserve, never to profit and loss.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from model.base import AccountType, TranslationType
from modules.consolidation import translation_service as ts


# ----------------------------------------------------------------------
# Helpers
# ----------------------------------------------------------------------
def _balance(
    code: str, account_type: AccountType, amount: str
) -> ts.AccountBalance:
    return ts.AccountBalance(
        account_code=code,
        account_name=code,
        account_type=account_type,
        balance=Decimal(amount),
    )


def _translate(balances, rates: ts.RateSet) -> ts.TranslationResult:
    """Translate a USD trial balance into IDR for March 2026."""
    return ts.translate_account_balances(
        balances,
        rates,
        entity_currency="USD",
        reporting_currency="IDR",
        period="2026-03",
    )


#: A rate set where every family is distinguishable.
RATES = ts.RateSet(
    closing=Decimal("2"),
    average=Decimal("1.8"),
    historical=Decimal("1.5"),
)


# ----------------------------------------------------------------------
# Rate selection
# ----------------------------------------------------------------------
def test_rate_set_maps_every_account_family() -> None:
    """Assets/liabilities -> closing, equity -> historical, P&L -> average."""
    assert RATES.for_account_type(AccountType.ASSET) == Decimal("2")
    assert RATES.for_account_type(AccountType.LIABILITY) == Decimal("2")
    assert RATES.for_account_type(AccountType.EQUITY) == Decimal("1.5")
    assert RATES.for_account_type(AccountType.REVENUE) == Decimal("1.8")
    assert RATES.for_account_type(AccountType.EXPENSE) == Decimal("1.8")


def test_rate_set_exposes_a_serialisable_snapshot() -> None:
    """The three rates can be stored alongside a report."""
    assert RATES.as_dict() == {
        "CLOSING": Decimal("2"),
        "AVERAGE": Decimal("1.8"),
        "HISTORICAL": Decimal("1.5"),
    }


def test_rate_set_defaults_to_one_for_same_currency() -> None:
    """No rate row is needed when functional and reporting currency match."""
    rates = ts.RateSet()
    assert rates.closing == ts.ONE
    assert rates.for_account_type(AccountType.ASSET) == ts.ONE


def test_rate_set_rejects_an_unknown_account_type() -> None:
    """A type without a translation rule must not be translated silently."""
    with pytest.raises(ValueError, match="tidak punya aturan translasi"):
        RATES.for_account_type("UNKNOWN")  # type: ignore[arg-type]


def test_as_rate_type_accepts_text_and_rejects_garbage() -> None:
    """Both an enum member and its text form are accepted."""
    assert ts.as_rate_type("closing") is TranslationType.CLOSING
    assert ts.as_rate_type(TranslationType.AVERAGE) is TranslationType.AVERAGE
    with pytest.raises(ValueError, match="CLOSING, AVERAGE"):
        ts.as_rate_type("SPOT")


# ----------------------------------------------------------------------
# Period handling
# ----------------------------------------------------------------------
def test_period_bounds_cover_the_whole_month() -> None:
    """March 2026 runs from the 1st to the 31st."""
    assert ts.period_bounds("2026-03") == (date(2026, 3, 1), date(2026, 3, 31))
    assert ts.period_end("2026-03") == date(2026, 3, 31)


def test_period_bounds_handle_a_leap_year() -> None:
    """February 2024 ends on the 29th."""
    assert ts.period_end("2024-02") == date(2024, 2, 29)


def test_period_bounds_reject_a_bad_format() -> None:
    """A free-text period would silently translate the wrong range."""
    with pytest.raises(ValueError, match="YYYY-MM"):
        ts.period_bounds("Maret 2026")


# ----------------------------------------------------------------------
# Rounding
# ----------------------------------------------------------------------
def test_money_rounding_is_half_up_at_four_decimals() -> None:
    """Stored money precision is 4 decimals with commercial rounding."""
    assert ts.quantize_money(Decimal("10.00005")) == Decimal("10.0001")
    assert ts.quantize_money(Decimal("10.00004")) == Decimal("10.0000")


def test_rate_rounding_is_half_up_at_six_decimals() -> None:
    """Rates keep the 6 decimals of ``Numeric(18, 6)``."""
    assert ts.quantize_rate(Decimal("15500.1234565")) == Decimal("15500.123457")


def test_convert_amount_never_returns_a_float() -> None:
    """The result is a ``Decimal`` with the money exponent."""
    result = ts.convert_amount(Decimal("100"), Decimal("15500"))
    assert isinstance(result, Decimal)
    assert result == Decimal("1550000.0000")
    assert result.as_tuple().exponent == -4


# ----------------------------------------------------------------------
# The three rate families
# ----------------------------------------------------------------------
def test_balance_sheet_uses_the_closing_rate() -> None:
    """Assets and liabilities are translated at the period-end rate."""
    result = _translate(
        [
            _balance("1100", AccountType.ASSET, "1000"),
            _balance("2100", AccountType.LIABILITY, "400"),
        ],
        RATES,
    )
    assert result.balance_sheet["1100"] == Decimal("2000.0000")
    assert result.balance_sheet["2100"] == Decimal("800.0000")
    assert result.total_assets == Decimal("2000.0000")
    assert result.total_liabilities == Decimal("800.0000")


def test_income_statement_uses_the_average_rate() -> None:
    """Revenue and expenses are translated at the period average rate."""
    result = _translate(
        [
            _balance("4100", AccountType.REVENUE, "200"),
            _balance("5100", AccountType.EXPENSE, "100"),
        ],
        RATES,
    )
    assert result.income_statement["4100"] == Decimal("360.0000")
    assert result.income_statement["5100"] == Decimal("180.0000")
    assert result.total_revenue == Decimal("360.0000")
    assert result.total_expense == Decimal("180.0000")
    assert result.net_income == Decimal("180.0000")


def test_equity_uses_the_historical_rate() -> None:
    """Contributed capital keeps the rate of its own date, not the closing one."""
    result = _translate(
        [_balance("3100", AccountType.EQUITY, "500")],
        RATES,
    )
    assert result.equity["3100"] == Decimal("750.0000")
    assert result.total_equity == Decimal("750.0000")


def test_same_currency_translation_keeps_the_amounts() -> None:
    """Functional currency == reporting currency needs no conversion at all."""
    result = ts.translate_account_balances(
        [_balance("1100", AccountType.ASSET, "1000")],
        ts.RateSet(),
        entity_currency="IDR",
        reporting_currency="IDR",
        period="2026-03",
    )
    assert result.is_identity is True
    assert result.balance_sheet["1100"] == Decimal("1000.0000")


# ----------------------------------------------------------------------
# Translation reserve
# ----------------------------------------------------------------------
def test_translation_reserve_goes_to_equity_not_profit_and_loss() -> None:
    """The difference between closing assets and historical equity is a reserve.

    Assets 1000 x 2 = 2000, liabilities 400 x 2 = 800, equity 500 x 1.5 = 750,
    so the reserve is 2000 - 800 - 750 = 450. Revenue and expense are translated
    with the average rate and must not change that number.
    """
    result = _translate(
        [
            _balance("1100", AccountType.ASSET, "1000"),
            _balance("2100", AccountType.LIABILITY, "400"),
            _balance("3100", AccountType.EQUITY, "500"),
            _balance("4100", AccountType.REVENUE, "200"),
            _balance("5100", AccountType.EXPENSE, "100"),
        ],
        RATES,
    )
    assert result.total_assets == Decimal("2000.0000")
    assert result.total_liabilities == Decimal("800.0000")
    assert result.total_equity == Decimal("750.0000")
    assert result.translation_reserve == Decimal("450.0000")
    # Equity including the reserve is the balance-sheet equity section.
    assert result.total_equity_with_reserve == Decimal("1200.0000")
    assert result.balance_difference == ts.ZERO
    # The reserve is reported separately; it never becomes P&L.
    assert result.net_income == Decimal("180.0000")
    assert Decimal("450.0000") not in result.income_statement.values()


def test_translation_reserve_can_be_negative() -> None:
    """A stronger reporting currency can produce a negative reserve."""
    assert ts.calculate_translation_reserve(
        Decimal("100"), Decimal("80"), Decimal("30")
    ) == Decimal("-10.0000")


def test_empty_trial_balance_has_no_reserve() -> None:
    """No accounts means no translation and no difference."""
    result = _translate([], RATES)
    assert result.balance_sheet == {}
    assert result.income_statement == {}
    assert result.equity == {}
    assert result.translation_reserve == ts.ZERO


def test_balances_of_the_same_account_are_summed() -> None:
    """Two rows for one account code are one line in the report."""
    result = _translate(
        [
            _balance("1100", AccountType.ASSET, "600"),
            _balance("1100", AccountType.ASSET, "400"),
        ],
        RATES,
    )
    assert result.balance_sheet["1100"] == Decimal("2000.0000")
    assert result.total_assets == Decimal("2000.0000")


# ----------------------------------------------------------------------
# Rate lookup edge cases that need no database
# ----------------------------------------------------------------------
def test_identity_rate_needs_no_stored_row() -> None:
    """``get_rate`` short-circuits a same-currency lookup to 1."""
    assert ts.get_rate(
        None, "usd", "USD", date(2026, 3, 31), TranslationType.CLOSING
    ) == ts.ONE


def test_invalid_currency_code_is_rejected_before_the_query() -> None:
    """A malformed ISO code must not reach PostgreSQL."""
    with pytest.raises(ValueError, match="3 huruf"):
        ts.get_rate(
            None, "US", "IDR", date(2026, 3, 31), TranslationType.CLOSING
        )


