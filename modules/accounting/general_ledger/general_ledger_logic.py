# ---- file: modules/accounting/general_ledger/general_ledger_logic.py ----
from __future__ import annotations
from uuid import UUID

import logging
from datetime import date
from decimal import Decimal
from typing import TYPE_CHECKING
from typing import Callable, List, Optional

from sqlalchemy.orm import Session

from core.access_scope import AccessScope
from core.base_logic import BaseLogic
from core.database import get_db_session
from modules.accounting.accounting_options import AccountOption
from modules.accounting.accounting_service import (
    get_account_balance,
    get_ledger_rows,
    load_accounts,
    parse_date,
)
from modules.accounting.general_ledger.general_ledger_state import (
    GeneralLedgerState,
    LedgerRow,
)

if TYPE_CHECKING:
    from core.permissions import EffectivePermissions

logger = logging.getLogger(__name__)


class GeneralLedgerLogic(BaseLogic):
    """Business logic and data access for the General Ledger module."""

    module_id = "accounting_general_ledger"

    def __init__(
        self,
        state: GeneralLedgerState,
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
        """Load accounts, then rebuild the ledger if an account is selected."""
        self.state.is_loading = True
        self._notify()
        try:
            with get_db_session() as session:
                self.state.accounts = self._load_accounts(session)
        except Exception:
            logger.exception("Failed to load general ledger filters")
            self.state.error_message = "Gagal memuat filter buku besar."
            self.state.is_loading = False
            self._notify()
            return
        self.state.is_loading = False
        self._load_ledger()

    def set_account(self, account_id: Optional[UUID]) -> None:
        """Select an account and reload the ledger."""
        self.state.selected_account_id = account_id
        self._load_ledger()

    def set_as_of_date(self, value: str) -> None:
        """Set an optional as-of date and reload the ledger."""
        self.state.as_of_date = value or ""
        self._load_ledger()

    # ------------------------------------------------------------------
    # Data access helpers
    # ------------------------------------------------------------------
    def _load_ledger(self) -> None:
        self.state.error_message = ""
        self.state.balance = Decimal("0")
        self.state.ledger_rows = []

        if self.state.selected_account_id is None:
            self._notify()
            return

        as_of = self._parse_as_of(self.state.as_of_date)
        try:
            with get_db_session() as session:
                account_id = self.state.selected_account_id
                self.state.balance = get_account_balance(
                    session, account_id, as_of, scope=self.scope
                )
                rows = get_ledger_rows(
                    session, account_id, as_of, scope=self.scope
                )
                self.state.ledger_rows = [
                    LedgerRow(
                        entry_code=row["entry_code"],
                        entry_date=row["entry_date"],
                        debit=row["debit"],
                        credit=row["credit"],
                        balance=row["balance"],
                    )
                    for row in rows
                ]
        except Exception:
            logger.exception("Failed to load ledger rows")
            self.state.error_message = "Gagal memuat buku besar."
        self._notify()

    def _load_accounts(self, session: Session) -> List[AccountOption]:
        return [
            AccountOption(
                id=account.id,
                code=account.code,
                name=account.name,
                account_type=account.account_type.value,
            )
            for account in load_accounts(session, scope=self.scope)
        ]

    @staticmethod
    def _parse_as_of(value: str) -> Optional[date]:
        raw = (value or "").strip()
        if not raw:
            return None
        return parse_date(raw)

    def _notify(self) -> None:
        if self.on_change:
            self.on_change()
