# ---- file: modules/accounting/financial_report/financial_report_logic.py ----
from __future__ import annotations

import logging
from datetime import date
from decimal import Decimal
from typing import TYPE_CHECKING
from typing import Callable, List, Optional

from sqlalchemy.orm import Session

from core.access_scope import AccessScope
from core.base_logic import BaseLogic
from core.database import get_db_session
from model.models import AccountType, ChartOfAccounts
from modules.accounting.accounting_service import get_account_balance, parse_date
from modules.accounting.financial_report.financial_report_state import (
    AccountBalanceRow,
    FinancialReportState,
)

if TYPE_CHECKING:
    from core.permissions import EffectivePermissions

logger = logging.getLogger(__name__)


class FinancialReportLogic(BaseLogic):
    """Business logic and data access for the Financial Report module."""

    module_id = "accounting_financial_report"

    def __init__(
        self,
        state: FinancialReportState,
        on_change: Callable[[], None],
        scope: Optional[AccessScope] = None,
        permissions: Optional["EffectivePermissions"] = None,
    ) -> None:
        super().__init__(state, on_change, permissions=permissions)
        self.scope = (
            scope if scope is not None else AccessScope.unresolved()
        )

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------
    def refresh(self) -> None:
        """Rebuild the financial report (balance sheet + income statement)."""
        self.state.is_loading = True
        self._notify()
        try:
            as_of = self._parse_as_of(self.state.as_of_date)
            with get_db_session() as session:
                self._build_report(session, as_of)
        except Exception:
            logger.exception("Failed to build financial report")
            self.state.error_message = "Gagal menyusun laporan keuangan."
        finally:
            self.state.is_loading = False
        self._notify()

    def set_as_of_date(self, value: str) -> None:
        """Set an optional as-of date and rebuild the report."""
        self.state.as_of_date = value or ""
        self.refresh()

    # ------------------------------------------------------------------
    # Report builders
    # ------------------------------------------------------------------
    def _build_report(self, session: Session, as_of: Optional[date]) -> None:
        accounts_query = session.query(ChartOfAccounts).filter(
            ChartOfAccounts.is_active.is_(True)
        )
        accounts = (
            self.scope.apply_with_shared(accounts_query, ChartOfAccounts)
            .order_by(ChartOfAccounts.code)
            .all()
        )

        asset_rows: List[AccountBalanceRow] = []
        liability_rows: List[AccountBalanceRow] = []
        equity_rows: List[AccountBalanceRow] = []
        revenue_rows: List[AccountBalanceRow] = []
        expense_rows: List[AccountBalanceRow] = []

        for account in accounts:
            balance = get_account_balance(session, account.id, as_of, scope=self.scope)
            row = AccountBalanceRow(
                code=account.code,
                name=account.name,
                balance=balance,
            )
            if account.account_type == AccountType.ASSET:
                asset_rows.append(row)
            elif account.account_type == AccountType.LIABILITY:
                liability_rows.append(row)
            elif account.account_type == AccountType.EQUITY:
                equity_rows.append(row)
            elif account.account_type == AccountType.REVENUE:
                revenue_rows.append(row)
            elif account.account_type == AccountType.EXPENSE:
                expense_rows.append(row)

        self.state.asset_rows = asset_rows
        self.state.liability_rows = liability_rows
        self.state.equity_rows = equity_rows
        self.state.revenue_rows = revenue_rows
        self.state.expense_rows = expense_rows

        self.state.total_assets = sum((r.balance for r in asset_rows), Decimal("0"))
        self.state.total_liabilities = sum(
            (r.balance for r in liability_rows), Decimal("0")
        )
        self.state.total_equity = sum((r.balance for r in equity_rows), Decimal("0"))
        self.state.total_revenue = sum((r.balance for r in revenue_rows), Decimal("0"))
        self.state.total_expense = sum((r.balance for r in expense_rows), Decimal("0"))
        self.state.net_income = self.state.total_revenue - self.state.total_expense

    @staticmethod
    def _parse_as_of(value: str) -> Optional[date]:
        raw = (value or "").strip()
        if not raw:
            return None
        return parse_date(raw)

    def _notify(self) -> None:
        if self.on_change:
            self.on_change()
