# ---- file: modules/accounting/coa/coa_state.py ----
from __future__ import annotations
from uuid import UUID

from dataclasses import dataclass, field
from typing import List, Optional


@dataclass
class AccountSnapshot:
    """Lightweight snapshot of a chart of accounts entry for UI rendering."""

    id: UUID
    code: str
    name: str
    account_type: str
    parent_code: str
    is_active: bool


@dataclass
class CoaState:
    """In-memory state for the Chart of Accounts module."""

    accounts: List[AccountSnapshot] = field(default_factory=list)
    search_query: str = ""
    is_loading: bool = False
    error_message: str = ""
    success_message: str = ""
