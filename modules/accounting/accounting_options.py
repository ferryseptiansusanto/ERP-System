# ---- file: modules/accounting/accounting_options.py ----
from __future__ import annotations

from dataclasses import dataclass


@dataclass
class AccountOption:
    """Lightweight snapshot of a chart of accounts entry for UI rendering."""

    id: int
    code: str
    name: str
    account_type: str
