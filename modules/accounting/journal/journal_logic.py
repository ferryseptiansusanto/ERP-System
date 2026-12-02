# ---- file: modules/accounting/journal/journal_logic.py ----
from __future__ import annotations

import json
import logging
from datetime import date
from decimal import Decimal
from typing import TYPE_CHECKING, Callable, List, Optional, Tuple
from uuid import UUID, uuid4

from sqlalchemy import or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from core.access_scope import AccessScope
from core.base_logic import BaseLogic
from core.context import context_manager
from core.database import get_db_session
from model.models import (
    AuditLog,
    ChartOfAccounts,
    DocumentStatus,
    JournalEntry,
    JournalEntryLine,
)
from modules.accounting.accounting_options import AccountOption
from modules.accounting.accounting_service import parse_date, parse_decimal
from modules.accounting.journal.journal_state import JournalSnapshot, JournalState
from modules.consolidation import period_closing_service

if TYPE_CHECKING:
    from core.permissions import EffectivePermissions

logger = logging.getLogger(__name__)


class JournalLogic(BaseLogic):
    """Business logic and data access for the Journal Entry module."""

    module_id = "accounting_journal"

    def __init__(
        self,
        state: JournalState,
        on_change: Callable[[], None],
        scope: Optional[AccessScope] = None,
        permissions: Optional["EffectivePermissions"] = None,
    ) -> None:
        super().__init__(
            state, on_change, permissions=permissions, scope=scope
        )

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------
    def refresh(self) -> None:
        """Load accounts and journal entries."""
        self.state.is_loading = True
        self._notify()
        try:
            with get_db_session() as session:
                self.state.accounts = self._load_accounts(session)
                self.state.entries = self._load_entries(session)
        except Exception:
            logger.exception("Failed to load journal data")
            self.state.error_message = "Gagal memuat data jurnal."
        finally:
            self.state.is_loading = False
        self._notify()

    def set_search(self, query: str) -> None:
        """Update the search filter and reload the list."""
        self.state.search_query = (query or "").strip()
        self.refresh()

    def create_entry(
        self,
        code: str,
        entry_date: str,
        note: str,
        lines: List[Tuple[Optional[UUID], str, str]],
        *,
        is_adjustment: bool = False,
        source_period: Optional[str] = None,
    ) -> None:
        """Create a posted journal entry.

        A ``CLOSED`` period accepts only an *adjustment* journal; a ``LOCKED``
        period accepts nothing. Supplying ``source_period`` turns the entry into
        a restatement of that closed/locked period, which must be booked in the
        following open period.
        """
        code = code.strip()
        note = note.strip()

        def mutate(session: Session) -> None:
            self._require("create")
            self.scope.require_branch("menyimpan data")
            if not code:
                raise ValueError("Nomor jurnal wajib diisi.")
            self._assert_code_available(session, code)

            parsed_date = parse_date(entry_date)
            parsed_lines = self._parse_lines(session, lines)
            self._assert_balanced(parsed_lines)
            self._persist_entry(
                session,
                code=code,
                parsed_date=parsed_date,
                note=note,
                parsed_lines=parsed_lines,
                is_adjustment=is_adjustment,
                source_period=source_period,
            )

        self._mutate(mutate, f"Jurnal '{code}' berhasil dibuat.")

    def create_restatement(
        self,
        code: str,
        closed_period: str,
        note: str,
        lines: List[Tuple[Optional[UUID], str, str]],
        *,
        entry_date: Optional[str] = None,
    ) -> None:
        """Book a correction for ``closed_period`` in the next open period.

        The source period is never reopened. The journal is dated in the
        following period (the first day unless ``entry_date`` says otherwise),
        flagged as an adjustment, and linked back through ``source_period``.
        """
        code = code.strip()
        note = note.strip()

        def mutate(session: Session) -> None:
            self._require("create")
            self.scope.require_branch("menyimpan jurnal restatement")
            if not code:
                raise ValueError("Nomor jurnal wajib diisi.")
            self._assert_code_available(session, code)

            company_id = self._posting_company_id()
            plan = period_closing_service.restatement_plan(
                session,
                period_closing_service.SCOPE_ENTITY,
                company_id,
                closed_period,
            )
            parsed_date = (
                parse_date(entry_date)
                if entry_date
                else date.fromisoformat(f"{plan.target_period}-01")
            )
            if (
                period_closing_service.period_of_date(parsed_date)
                != plan.target_period
            ):
                raise ValueError(
                    f"Restatement periode {plan.source_period} harus "
                    f"dibukukan pada periode {plan.target_period}."
                )

            parsed_lines = self._parse_lines(session, lines)
            self._assert_balanced(parsed_lines)
            self._persist_entry(
                session,
                code=code,
                parsed_date=parsed_date,
                note=note,
                parsed_lines=parsed_lines,
                is_adjustment=True,
                source_period=plan.source_period,
            )

        self._mutate(mutate, f"Restatement jurnal '{code}' berhasil dibuat.")

    def delete_entry(self, entry_id: UUID) -> None:
        def mutate(session: Session) -> None:
            self._require("delete")
            entry = self._get_entry(session, entry_id)
            company_id = entry.company_id or self._posting_company_id()
            # A closed period keeps its posted journals; a locked one keeps
            # everything. Corrections go through a restatement instead.
            period_closing_service.assert_period_mutable(
                session,
                period_closing_service.SCOPE_ENTITY,
                company_id,
                period_closing_service.period_of_date(entry.entry_date),
            )
            # scope-exempt: audit_logs adalah tabel global tanpa company/branch.
            session.add(
                AuditLog(
                    table_name="journal_entries",
                    record_id=entry.id,
                    action="DELETE",
                    old_values=json.dumps(
                        {
                            "code": entry.code,
                            "entry_date": entry.entry_date.isoformat(),
                            "is_adjustment": entry.is_adjustment,
                            "source_period": entry.source_period,
                        },
                        sort_keys=True,
                    ),
                    user_id=self._actor_id(),
                )
            )
            session.delete(entry)

        self._mutate(mutate, "Jurnal berhasil dihapus.")

    # ------------------------------------------------------------------
    # Posting guards (period closing / restatement)
    # ------------------------------------------------------------------
    def _assert_code_available(self, session: Session, code: str) -> None:
        """Refuse a duplicate journal number."""
        if session.query(JournalEntry).filter(JournalEntry.code == code).first():
            raise ValueError(f"Nomor jurnal '{code}' sudah digunakan.")

    @staticmethod
    def _assert_balanced(
        parsed_lines: List[Tuple[Optional[UUID], Decimal, Decimal]]
    ) -> None:
        """Refuse an unbalanced set of lines before writing anything."""
        total_debit = sum(debit for _, debit, _ in parsed_lines)
        total_credit = sum(credit for _, _, credit in parsed_lines)
        if total_debit != total_credit:
            raise ValueError("Total debit dan kredit harus seimbang.")

    def _posting_company_id(self) -> UUID:
        """Return the active company, which owns the period status."""
        company_id = self.scope.company_id
        if company_id is None:
            raise ValueError(
                "Pilih perusahaan aktif terlebih dahulu sebelum "
                "menyimpan jurnal."
            )
        return company_id

    def _persist_entry(
        self,
        session: Session,
        *,
        code: str,
        parsed_date: date,
        note: str,
        parsed_lines: List[Tuple[Optional[UUID], Decimal, Decimal]],
        is_adjustment: bool,
        source_period: Optional[str],
    ) -> None:
        """Validate the period status and append the journal + audit row.

        ``CLOSED`` allows only an adjustment journal, ``LOCKED`` allows nothing.
        A ``source_period`` is a restatement link and must point at a closed
        period whose next period is the entry's own period.
        """
        company_id = self._posting_company_id()
        entry_period = period_closing_service.period_of_date(parsed_date)

        normalized_source: Optional[str] = None
        if source_period:
            if not is_adjustment:
                raise ValueError(
                    "Jurnal dengan periode koreksi harus berupa jurnal "
                    "penyesuaian."
                )
            plan = period_closing_service.restatement_plan(
                session,
                period_closing_service.SCOPE_ENTITY,
                company_id,
                source_period,
            )
            if entry_period != plan.target_period:
                raise ValueError(
                    f"Restatement periode {plan.source_period} harus "
                    f"dibukukan pada periode {plan.target_period}."
                )
            normalized_source = plan.source_period

        period_closing_service.assert_can_post(
            session,
            period_closing_service.SCOPE_ENTITY,
            company_id,
            entry_period,
            is_adjustment=is_adjustment,
        )

        entry = JournalEntry(
            id=uuid4(),
            **self.scope.stamp(),
            code=code,
            entry_date=parsed_date,
            note=note or None,
            status=DocumentStatus.DONE,
            is_adjustment=is_adjustment,
            source_period=normalized_source,
        )
        for account_id, debit, credit in parsed_lines:
            entry.lines.append(
                JournalEntryLine(
                    account_id=account_id, debit=debit, credit=credit
                )
            )
        session.add(entry)
        self._record_journal_audit(
            session,
            entry,
            "RESTATEMENT" if normalized_source else "CREATE",
        )

    def _record_journal_audit(
        self, session: Session, entry: JournalEntry, action: str
    ) -> None:
        """Append the audit row that makes a restatement traceable."""
        # scope-exempt: audit_logs adalah tabel global tanpa company/branch.
        session.add(
            AuditLog(
                table_name="journal_entries",
                record_id=entry.id,
                action=action,
                new_values=json.dumps(
                    {
                        "code": entry.code,
                        "entry_date": entry.entry_date.isoformat(),
                        "status": entry.status.value,
                        "is_adjustment": entry.is_adjustment,
                        "source_period": entry.source_period,
                    },
                    sort_keys=True,
                ),
                user_id=self._actor_id(),
            )
        )

    def _actor_id(self) -> Optional[UUID]:
        """Return the signed-in user id, when the context exposes one."""
        if self.permissions is not None and self.permissions.user_id is not None:
            return self.permissions.user_id
        context = context_manager.peek()
        return context.user_id if context is not None else None

    # ------------------------------------------------------------------
    # Data access helpers
    # ------------------------------------------------------------------
    def _load_entries(self, session: Session) -> List[JournalSnapshot]:
        query = session.query(JournalEntry).options(
            joinedload(JournalEntry.lines).joinedload(JournalEntryLine.account)
        )
        search = self.state.search_query.strip()
        if search:
            like = f"%{search}%"
            query = query.filter(
                or_(
                    JournalEntry.code.ilike(like),
                    JournalEntry.note.ilike(like),
                )
            )
        query = self.scope.apply(query, JournalEntry)
        entries = query.order_by(JournalEntry.id.desc()).all()
        return [self._to_snapshot(entry) for entry in entries]

    def _load_accounts(self, session: Session) -> List[AccountOption]:
        # Accounts are company-scoped master data with company-less template
        # rows, so the shared-aware filter applies here as well.
        query = self.scope.apply_with_shared(
            session.query(ChartOfAccounts), ChartOfAccounts
        )
        accounts = query.order_by(ChartOfAccounts.code).all()
        return [
            AccountOption(
                id=account.id,
                code=account.code,
                name=account.name,
                account_type=account.account_type.value,
            )
            for account in accounts
        ]

    def _is_account_visible(self, account: ChartOfAccounts) -> bool:
        """True when ``account`` belongs to the active company or is shared."""
        return self.scope.matches_company_or_shared(account.company_id)

    def _get_entry(self, session: Session, entry_id: UUID) -> JournalEntry:
        entry = session.get(JournalEntry, entry_id)
        if entry is None or not self.scope.matches(
            entry.company_id, entry.branch_id
        ):
            raise ValueError("Jurnal tidak ditemukan pada cabang aktif.")
        return entry

    def _parse_lines(
        self, session: Session, lines: List[Tuple[Optional[UUID], str, str]]
    ) -> List[Tuple[Optional[UUID], Decimal, Decimal]]:
        if not lines:
            raise ValueError("Minimal satu baris jurnal wajib diisi.")
        parsed: List[Tuple[UUID, Decimal, Decimal]] = []
        for account_id, raw_debit, raw_credit in lines:
            if not account_id:
                raise ValueError("Akun pada baris jurnal wajib dipilih.")
            account = session.get(ChartOfAccounts, account_id)
            if account is None or not self._is_account_visible(account):
                raise ValueError("Salah satu akun tidak ditemukan.")
            debit = parse_decimal(raw_debit, "Debit")
            credit = parse_decimal(raw_credit, "Kredit")
            if debit == 0 and credit == 0:
                raise ValueError("Setiap baris harus memiliki nilai debit atau kredit.")
            if debit < 0 or credit < 0:
                raise ValueError("Nilai debit dan kredit tidak boleh negatif.")
            parsed.append((account_id, debit, credit))
        return parsed

    @staticmethod
    def _to_snapshot(entry: JournalEntry) -> JournalSnapshot:
        total_debit = sum((line.debit for line in entry.lines), Decimal("0"))
        total_credit = sum((line.credit for line in entry.lines), Decimal("0"))
        return JournalSnapshot(
            id=entry.id,
            code=entry.code,
            entry_date=entry.entry_date.isoformat() if entry.entry_date else "",
            status=entry.status.value,
            note=entry.note or "",
            total_debit=total_debit,
            total_credit=total_credit,
            is_adjustment=bool(entry.is_adjustment),
            source_period=entry.source_period or "",
        )

    # ------------------------------------------------------------------
    # Mutation wrapper (transaction + messaging)
    # ------------------------------------------------------------------
    def _mutate(
        self, operation: Callable[[Session], None], success_message: str
    ) -> None:
        self.state.error_message = ""
        self.state.success_message = ""
        try:
            # Group mode (consolidation) is read-only: there is no single
            # company/branch to own the write.
            self.require_writable()
            with get_db_session() as session:
                operation(session)
        except ValueError as exc:
            self.state.error_message = str(exc)
            logger.warning("Journal operation rejected: %s", exc)
        except IntegrityError as exc:
            self.state.error_message = (
                "Data duplikat atau melanggar aturan integritas."
            )
            logger.warning("Journal operation integrity error: %s", exc)
        except Exception:
            logger.exception("Unexpected error during journal operation")
            self.state.error_message = "Terjadi kesalahan tak terduga."
        else:
            self.state.success_message = success_message
        self.refresh()

    def _notify(self) -> None:
        if self.on_change:
            self.on_change()
