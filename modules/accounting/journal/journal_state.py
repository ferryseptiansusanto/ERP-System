# ---- file: modules/accounting/journal/journal_state.py ----
from __future__ import annotations
from uuid import UUID

from dataclasses import dataclass, field
from decimal import Decimal
from typing import List

from modules.accounting.accounting_options import AccountOption


@dataclass
class JournalSnapshot:
    """Lightweight snapshot of a journal entry for UI rendering."""

    id: UUID
    code: str
    entry_date: str
    status: str
    note: str
    total_debit: Decimal
    total_credit: Decimal
    is_adjustment: bool = False
    source_period: str = ""


@dataclass
class JournalState:
    """In-memory state for the Journal module."""

    entries: List[JournalSnapshot] = field(default_factory=list)
    accounts: List[AccountOption] = field(default_factory=list)
    search_query: str = ""
    is_loading: bool = False
    error_message: str = ""
    success_message: str = ""
