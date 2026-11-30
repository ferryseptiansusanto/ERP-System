# ---- file: modules/accounting/accounting_service.py ----
from __future__ import annotations
from uuid import UUID

from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import List, Optional

from sqlalchemy.orm import Session, joinedload

from core.access_scope import AccessScope
from model.models import (
    AccountType,
    ChartOfAccounts,
    DocumentStatus,
    JournalEntry,
    JournalEntryLine,
)


def parse_decimal(value: str, field_label: str) -> Decimal:
    """Parse a user-supplied decimal string, defaulting empty input to zero."""
    raw = (value or "").strip().replace(",", "")
    if raw == "":
        return Decimal("0")
    try:
        return Decimal(raw)
    except (InvalidOperation, ValueError) as exc:
        raise ValueError(f"{field_label} harus berupa angka yang valid.") from exc


def parse_date(value: str) -> date:
    """Parse a YYYY-MM-DD date string, defaulting empty input to today."""
    raw = (value or "").strip()
    if not raw:
        return date.today()
    try:
        return datetime.strptime(raw, "%Y-%m-%d").date()
    except ValueError as exc:
        raise ValueError("Tanggal harus dalam format YYYY-MM-DD.") from exc


def get_account_balance(
    session: Session,
    account_id: UUID,
    as_of: Optional[date] = None,
    scope: Optional[AccessScope] = None,
) -> Decimal:
    """Compute the debit/credit balance of an account from posted journal lines.

    The sign convention used across this module is:
        ASSET/EXPENSE = debit normal, LIABILITY/EQUITY/REVENUE = credit normal.
    """
    query = (
        session.query(JournalEntryLine)
        .join(JournalEntry, JournalEntryLine.journal_entry_id == JournalEntry.id)
        .filter(
            JournalEntryLine.account_id == account_id,
            JournalEntry.status == DocumentStatus.DONE,
        )
    )
    if scope is not None:
        query = scope.apply(query, JournalEntry)
    if as_of:
        query = query.filter(JournalEntry.entry_date <= as_of)

    account = session.get(ChartOfAccounts, account_id)
    total_debit = sum((line.debit for line in query.all()), Decimal("0"))
    total_credit = sum((line.credit for line in query.all()), Decimal("0"))

    if account is None:
        return total_debit - total_credit

    if account.account_type in (AccountType.ASSET, AccountType.EXPENSE):
        return total_debit - total_credit
    return total_credit - total_debit


def load_accounts(
    session: Session, scope: Optional[AccessScope] = None
) -> List[ChartOfAccounts]:
    """Return accounts ordered by code, optionally scoped to a company."""
    query = session.query(ChartOfAccounts)
    if scope is not None:
        query = scope.apply_with_shared(query, ChartOfAccounts)
    return query.order_by(ChartOfAccounts.code).all()


def get_ledger_rows(
    session: Session,
    account_id: UUID,
    as_of: Optional[date] = None,
    scope: Optional[AccessScope] = None,
) -> List[dict]:
    """Return journal lines for an account with a running balance."""
    query = (
        session.query(JournalEntryLine)
        .join(JournalEntry, JournalEntryLine.journal_entry_id == JournalEntry.id)
        .options(
            joinedload(JournalEntryLine.journal_entry),
            joinedload(JournalEntryLine.account),
        )
        .filter(
            JournalEntryLine.account_id == account_id,
            JournalEntry.status == DocumentStatus.DONE,
        )
        .order_by(JournalEntry.entry_date, JournalEntry.id)
    )
    if scope is not None:
        query = scope.apply(query, JournalEntry)
    if as_of:
        query = query.filter(JournalEntry.entry_date <= as_of)

    account = session.get(ChartOfAccounts, account_id)
    is_debit_normal = (
        account is not None
        and account.account_type in (AccountType.ASSET, AccountType.EXPENSE)
    )

    balance = Decimal("0")
    rows: List[dict] = []
    for line in query.all():
        if is_debit_normal:
            balance += line.debit - line.credit
        else:
            balance += line.credit - line.debit
        rows.append(
            {
                "entry_code": line.journal_entry.code if line.journal_entry else "",
                "entry_date": line.journal_entry.entry_date.isoformat()
                if line.journal_entry and line.journal_entry.entry_date
                else "",
                "debit": line.debit,
                "credit": line.credit,
                "balance": balance,
            }
        )
    return rows
