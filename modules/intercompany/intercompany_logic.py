"""Business logic for the intercompany module (``group_intercompany``).

The module lets a group accountant:

* record both sides of an intercompany transaction, with the amount converted to
  the group's reporting currency at the transaction date,
* see the reconciliation of every entity pair before consolidation,
* run the automatic elimination only when every pair is balanced, and
* reopen an elimination for a correction (audited through the application log).

``group_intercompany`` spans companies and its tables are global, so
``AccessScope`` does not apply: access is decided by the permission catalog and
by group membership, exactly like ``modules.group``.
"""

from __future__ import annotations

import logging
from datetime import date, datetime, timezone
from decimal import Decimal
from typing import TYPE_CHECKING, Callable, Dict, List, Optional
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from core.base_logic import BaseLogic
from core.database import get_db_session
from core.parsing import parse_date, parse_decimal
from model.base import TranslationType
from model.company import Company
from model.group import ReportingGroup
from model.intercompany import IntercompanyTransaction
from modules.consolidation import translation_service
from modules.intercompany import intercompany_service
from modules.intercompany.intercompany_state import (
    DocTypeOption,
    EntityOption,
    GroupOption,
    IntercompanyState,
    ReconciliationSnapshot,
    TransactionSnapshot,
)

if TYPE_CHECKING:
    from core.access_scope import AccessScope
    from core.permissions import EffectivePermissions

logger = logging.getLogger(__name__)

ZERO = Decimal("0.0000")


class IntercompanyLogic(BaseLogic):
    """Business logic and data access for intercompany reconciliation."""

    module_id = "group_intercompany"

    def __init__(
        self,
        state: IntercompanyState,
        on_change: Callable[[], None],
        permissions: Optional["EffectivePermissions"] = None,
        scope: Optional["AccessScope"] = None,
    ) -> None:
        super().__init__(state, on_change, permissions=permissions, scope=scope)
        self.state.doc_types = [
            DocTypeOption(value=value, label=intercompany_service.DOC_TYPE_LABELS[value])
            for value in intercompany_service.DOC_TYPES
        ]
        #: Report produced by the last refresh (never rendered directly).
        self._last_report: Optional[
            intercompany_service.ReconciliationReport
        ] = None

    # ------------------------------------------------------------------
    # Public API — reads
    # ------------------------------------------------------------------
    def refresh(self) -> None:
        """Reload groups, entities, transactions, and the reconciliation."""
        self.state.is_loading = True
        self._notify()
        try:
            with get_db_session() as session:
                self.state.groups = self._load_groups(session)
                self.state.entities = self._load_entities(session)
                self._keep_group_selection()
                self._load_group_data(session, self.state.selected_group_id)
        except ValueError as exc:
            self.state.error_message = str(exc)
        except Exception:
            logger.exception("Failed to load intercompany data")
            self.state.error_message = "Gagal memuat data intercompany."
        finally:
            self.state.is_loading = False
        self._notify()

    def select_group(self, group_id: Optional[UUID]) -> None:
        """Show the transactions and reconciliation of ``group_id``."""
        self.state.selected_group_id = group_id
        self.state.error_message = ""
        self.state.success_message = ""
        self.refresh()

    def set_as_of_date(self, value: str) -> None:
        """Limit the reconciliation to a cut-off date (``YYYY-MM-DD``)."""
        raw = (value or "").strip()
        if raw:
            try:
                parse_date(raw)
            except ValueError as exc:
                self.state.error_message = str(exc)
                self.state.success_message = ""
                self._notify()
                return
        self.state.as_of_date = raw
        self.state.error_message = ""
        self.state.success_message = ""
        self.refresh()

    def reconcile(self) -> None:
        """Recompute the report and tell the user whether consolidation is safe."""
        self.state.error_message = ""
        self.state.success_message = ""
        self.refresh()
        report = self._last_report
        if report is None:
            return
        if not report.lines:
            self.state.success_message = (
                "Belum ada transaksi intercompany terbuka pada grup ini."
            )
            self._notify()
            return
        try:
            report.assert_reconciled(self._entity_labels())
        except ValueError as exc:
            self.state.error_message = str(exc)
        else:
            self.state.success_message = (
                f"Rekonsiliasi seimbang: {report.transaction_count} transaksi "
                f"pada {len(report.lines)} pasangan entitas."
            )
        self._notify()

    # ------------------------------------------------------------------
    # Public API — writes
    # ------------------------------------------------------------------
    def record_transaction(
        self,
        from_entity_id: Optional[UUID],
        to_entity_id: Optional[UUID],
        transaction_date: str,
        doc_type: str,
        doc_number: str,
        amount: str,
        currency: str,
    ) -> None:
        """Record one side of an intercompany transaction.

        Both entities must be members of the selected group on the transaction
        date, otherwise the transaction belongs outside the group and must not be
        eliminated. The amount is stored in its own currency and translated into
        the group currency with the rate of the transaction date.
        """
        try:
            day = parse_date(transaction_date)
            value = translation_service.quantize_money(
                parse_decimal(amount, "Nilai transaksi")
            )
        except ValueError as exc:
            # Bad user input is reported through the state, never raised into
            # the Flet event handler.
            self.state.error_message = str(exc)
            self.state.success_message = ""
            self._notify()
            return
        code = (doc_number or "").strip()
        doc = (doc_type or "").strip().upper()
        ccy = (currency or "").strip().upper()

        def mutate(session: Session) -> None:
            self._require("create")
            group = self._get_group(session, self.state.selected_group_id)
            if from_entity_id is None or to_entity_id is None:
                raise ValueError("Entitas asal dan entitas tujuan wajib dipilih.")
            if from_entity_id == to_entity_id:
                raise ValueError("Entitas asal dan tujuan tidak boleh sama.")
            self._require_entity(session, from_entity_id, "Entitas asal")
            self._require_entity(session, to_entity_id, "Entitas tujuan")
            if doc not in intercompany_service.DOC_TYPES:
                raise ValueError("Jenis dokumen intercompany tidak dikenal.")
            if not code:
                raise ValueError("Nomor dokumen wajib diisi.")
            if value <= ZERO:
                raise ValueError("Nilai transaksi harus lebih dari 0.")
            if len(ccy) != 3 or not ccy.isalpha():
                raise ValueError(
                    "Mata uang harus 3 huruf sesuai ISO 4217 (mis. IDR)."
                )

            members = intercompany_service.load_member_entity_ids(
                session, group.id, day
            )
            if from_entity_id not in members:
                raise ValueError(
                    "Entitas asal bukan anggota aktif grup pada tanggal transaksi."
                )
            if to_entity_id not in members:
                raise ValueError(
                    "Entitas tujuan bukan anggota aktif grup pada tanggal transaksi."
                )

            converted = translation_service.convert_to_group_currency(
                session,
                value,
                ccy,
                group.id,
                day,
                TranslationType.CLOSING,
            )
            session.add(
                IntercompanyTransaction(
                    group_id=group.id,
                    from_entity_id=from_entity_id,
                    to_entity_id=to_entity_id,
                    transaction_date=day,
                    doc_type=doc,
                    doc_number=code,
                    amount=value,
                    currency=ccy,
                    amount_in_group_ccy=converted,
                    is_eliminated=False,
                    eliminated_at=None,
                )
            )

        self._mutate(mutate, f"Transaksi intercompany '{code}' berhasil dicatat.")

    def eliminate(self) -> None:
        """Eliminate every reconciled pair of the selected group.

        The reconciliation is mandatory: an unbalanced pair raises before a single
        row is touched, so a partial elimination can never be committed.
        """
        eliminated_at = datetime.now(timezone.utc)

        def mutate(session: Session) -> None:
            self._require("update")
            group = self._get_group(session, self.state.selected_group_id)
            as_of = self._as_of_date()
            entries = intercompany_service.load_entries(
                session, group.id, as_of, include_eliminated=False
            )
            if not entries:
                raise ValueError(
                    "Tidak ada transaksi intercompany terbuka untuk dieliminasi."
                )
            report = intercompany_service.build_reconciliation(
                group.id, entries, as_of_date=as_of
            )
            report.assert_reconciled(self._entity_labels())
            plan = intercompany_service.build_elimination_plan(report, entries)
            if plan.is_empty:
                raise ValueError(
                    "Tidak ada pasangan transaksi yang dapat dieliminasi."
                )

            self.state.eliminated_rows = intercompany_service.mark_eliminated(
                session, plan.transaction_ids, eliminated_at
            )

        self._mutate(mutate, "Eliminasi intercompany selesai.")

    def reopen_transaction(self, transaction_id: Optional[UUID]) -> None:
        """Undo the elimination flag of one transaction for a correction."""
        if transaction_id is None:
            self.state.error_message = "Pilih transaksi terlebih dahulu."
            self._notify()
            return

        def mutate(session: Session) -> None:
            self._require("update")
            row = session.get(IntercompanyTransaction, transaction_id)
            if row is None or row.group_id != self.state.selected_group_id:
                raise ValueError(
                    "Transaksi intercompany tidak ditemukan pada grup ini."
                )
            if not row.is_eliminated:
                raise ValueError("Transaksi ini belum dieliminasi.")
            row.is_eliminated = False
            row.eliminated_at = None
            logger.info("Intercompany transaction %s reopened", row.id)

        self._mutate(mutate, "Eliminasi transaksi dibatalkan.")

    # ------------------------------------------------------------------
    # Data access helpers
    # ------------------------------------------------------------------
    def _load_groups(self, session: Session) -> List[GroupOption]:
        """Active reporting groups, used by the group selector."""
        stmt = (
            select(ReportingGroup)
            .where(ReportingGroup.is_active.is_(True))
            .order_by(ReportingGroup.code)
        )
        return [
            GroupOption(
                id=group.id,
                label=f"{group.code} — {group.name}",
                reporting_currency=group.reporting_currency,
            )
            for group in session.scalars(stmt).all()
        ]

    def _load_entities(self, session: Session) -> List[EntityOption]:
        """Active companies, used by the from/to dropdowns."""
        stmt = (
            select(Company)
            .where(Company.is_active.is_(True))
            .order_by(Company.code)
        )
        return [
            EntityOption(
                id=company.id,
                label=f"{company.code} — {company.name}",
                currency_code=company.currency_code,
            )
            for company in session.scalars(stmt).all()
        ]

    def _keep_group_selection(self) -> None:
        """Drop a stale selection and default to the first group."""
        ids = {group.id for group in self.state.groups}
        if self.state.selected_group_id not in ids:
            self.state.selected_group_id = (
                self.state.groups[0].id if self.state.groups else None
            )

    def _load_group_data(
        self, session: Session, group_id: Optional[UUID]
    ) -> None:
        """Load the transactions and reconciliation of one group."""
        self._last_report = None
        self.state.transactions = []
        self.state.reconciliations = []
        self.state.open_count = 0
        self.state.difference_total = ZERO
        self.state.is_reconciled = True

        selected = next(
            (group for group in self.state.groups if group.id == group_id), None
        )
        if selected is None:
            self.state.selected_group_id = None
            self.state.selected_group_label = ""
            self.state.reporting_currency = ""
            return

        self.state.selected_group_id = selected.id
        self.state.selected_group_label = selected.label
        self.state.reporting_currency = selected.reporting_currency

        as_of = self._as_of_date()
        entries = intercompany_service.load_entries(session, selected.id, as_of)
        report = intercompany_service.build_reconciliation(
            selected.id, entries, as_of_date=as_of
        )
        labels = self._entity_labels()
        self.state.transactions = [
            self._transaction_snapshot(entry, labels) for entry in entries
        ]
        self._apply_report(report, labels)
        self._last_report = report

    @staticmethod
    def _transaction_snapshot(entry, labels) -> TransactionSnapshot:
        """Map a service snapshot and the entity labels onto UI state."""
        return TransactionSnapshot(
            id=entry.id,
            transaction_date=entry.transaction_date,
            doc_type=entry.doc_type,
            doc_type_label=intercompany_service.DOC_TYPE_LABELS.get(
                entry.doc_type, entry.doc_type
            ),
            doc_number=entry.doc_number,
            from_label=labels.get(entry.from_entity_id, str(entry.from_entity_id)),
            to_label=labels.get(entry.to_entity_id, str(entry.to_entity_id)),
            amount=entry.amount,
            currency=entry.currency,
            amount_in_group_ccy=entry.amount_in_group_ccy,
            is_eliminated=entry.is_eliminated,
            eliminated_at=entry.eliminated_at,
        )

    def _apply_report(self, report, labels) -> None:
        """Copy the report totals into the UI state."""
        self.state.reconciliations = [
            ReconciliationSnapshot(
                pair_label=(
                    f"{labels.get(line.first_entity_id, str(line.first_entity_id))}"
                    f" ↔ "
                    f"{labels.get(line.second_entity_id, str(line.second_entity_id))}"
                ),
                first_to_second=line.first_to_second,
                second_to_first=line.second_to_first,
                difference=line.difference,
                is_reconciled=line.is_reconciled,
                transaction_count=line.transaction_count,
            )
            for line in report.lines
        ]
        self.state.is_reconciled = report.is_reconciled
        self.state.difference_total = report.difference_total
        self.state.open_count = report.transaction_count

    def _entity_labels(self) -> Dict[UUID, str]:
        """Map company ids to the labels loaded for the dropdowns."""
        return {entity.id: entity.label for entity in self.state.entities}

    def _as_of_date(self) -> Optional[date]:
        """Parse the optional cut-off date of the module."""
        raw = (self.state.as_of_date or "").strip()
        return parse_date(raw) if raw else None

    # ------------------------------------------------------------------
    # Validation
    # ------------------------------------------------------------------
    def _get_group(
        self, session: Session, group_id: Optional[UUID]
    ) -> ReportingGroup:
        """Return the selected group or raise a user-facing error."""
        if group_id is None:
            raise ValueError("Pilih grup konsolidasi terlebih dahulu.")
        group = session.get(ReportingGroup, group_id)
        if group is None:
            raise ValueError("Grup konsolidasi tidak ditemukan.")
        if not group.is_active:
            raise ValueError("Grup konsolidasi tidak aktif.")
        return group

    def _require_entity(
        self, session: Session, target_entity_id: Optional[UUID], label: str
    ) -> Company:
        """Return an active company or raise a user-facing error."""
        if target_entity_id is None:
            raise ValueError(f"{label} wajib dipilih.")
        company = session.get(Company, target_entity_id)
        if company is None:
            raise ValueError(f"{label} tidak ditemukan.")
        if not company.is_active:
            raise ValueError(f"{label} tidak aktif.")
        return company

    # ------------------------------------------------------------------
    # Mutation wrapper (transaction + messaging)
    # ------------------------------------------------------------------
    def _mutate(
        self, operation: Callable[[Session], None], success_message: str
    ) -> None:
        self.state.error_message = ""
        self.state.success_message = ""
        self.state.eliminated_rows = 0
        try:
            # Mode grup (konsolidasi) bersifat read-only untuk semua penulisan.
            self.require_writable()
            with get_db_session() as session:
                operation(session)
        except ValueError as exc:
            self.state.error_message = str(exc)
            logger.warning("Intercompany operation rejected: %s", exc)
        except IntegrityError as exc:
            self.state.error_message = (
                "Data duplikat atau melanggar aturan integritas."
            )
            logger.warning("Intercompany integrity error: %s", exc)
        except Exception:
            logger.exception("Unexpected error during intercompany operation")
            self.state.error_message = "Terjadi kesalahan tak terduga."
        else:
            self.state.success_message = success_message
        self.refresh()

    def _notify(self) -> None:
        if self.on_change:
            self.on_change()




