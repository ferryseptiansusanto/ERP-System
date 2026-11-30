# ---- file: modules/accounting/general_ledger/general_ledger_state.py ----
from __future__ import annotations
from uuid import UUID

from dataclasses import dataclass, field
from decimal import Decimal
from typing import List, Optional

from modules.accounting.accounting_options import AccountOption


@dataclass
class LedgerRow:
    """A single journal line shown on the general ledger."""

    entry_code: str
    entry_date: str
    debit: Decimal
    credit: Decimal
    balance: Decimal


@dataclass
class GeneralLedgerState:
    """In-memory state for the General Ledger (Buku Besar) module."""

    accounts: List[AccountOption] = field(default_factory=list)
    selected_account_id: Optional[UUID] = None
    as_of_date: str = ""
    balance: Decimal = Decimal("0")
    ledger_rows: List[LedgerRow] = field(default_factory=list)
    is_loading: bool = False
    error_message: str = ""
