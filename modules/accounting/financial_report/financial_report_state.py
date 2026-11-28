# ---- file: modules/accounting/financial_report/financial_report_state.py ----
from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from typing import List


@dataclass
class AccountBalanceRow:
    """A single account balance shown in a financial report."""

    code: str
    name: str
    balance: Decimal


@dataclass
class FinancialReportState:
    """In-memory state for the Financial Report module."""

    as_of_date: str = ""
    total_assets: Decimal = Decimal("0")
    total_liabilities: Decimal = Decimal("0")
    total_equity: Decimal = Decimal("0")
    total_revenue: Decimal = Decimal("0")
    total_expense: Decimal = Decimal("0")
    net_income: Decimal = Decimal("0")
    asset_rows: List[AccountBalanceRow] = field(default_factory=list)
    liability_rows: List[AccountBalanceRow] = field(default_factory=list)
    equity_rows: List[AccountBalanceRow] = field(default_factory=list)
    revenue_rows: List[AccountBalanceRow] = field(default_factory=list)
    expense_rows: List[AccountBalanceRow] = field(default_factory=list)
    is_loading: bool = False
    error_message: str = ""
