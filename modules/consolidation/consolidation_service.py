"""Consolidation pipeline for a reporting group.

The rules order consolidation as *aggregate + translate*, then *eliminate*
(``24-ownership-consolidation.md``). This module wires the two engines built for
Tahap 5 into one call:

1. **Gate** — the intercompany reconciliation must be balanced. A difference
   raises before a single translation query runs, which is what "validasi
   rekonsiliasi sebelum konsolidasi" means in practice.
2. **Translate** — :func:`~modules.consolidation.translation_service.translate_group`
   aggregates every active member in the group currency and books the
   translation reserve in equity.
3. **Eliminate** — the reconciled pairs become an elimination plan and their
   transaction rows are flagged as eliminated automatically.

The service never commits: the caller owns the session and its transaction, so a
failed step leaves nothing behind. Posting the elimination plan to the specific
accounts (``intercompany_accounts``) and presenting the consolidated statements
belongs to the consolidation report stage.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal
from uuid import UUID

from sqlalchemy.orm import Session

from modules.consolidation import translation_service
from modules.intercompany import intercompany_service


@dataclass(frozen=True)
class ConsolidationResult:
    """Everything the consolidation step produced for one group and period."""

    group_id: UUID
    period: str
    translation: translation_service.GroupTranslation
    reconciliation: intercompany_service.ReconciliationReport
    elimination_plan: intercompany_service.EliminationPlan
    eliminated_transactions: int = 0

    @property
    def reporting_currency(self) -> str:
        """Currency every member was translated into."""
        return self.translation.reporting_currency

    @property
    def is_reconciled(self) -> bool:
        """True when the gate passed (always true for a returned result)."""
        return self.reconciliation.is_reconciled

    @property
    def has_eliminations(self) -> bool:
        """True when at least one pair was eliminated."""
        return not self.elimination_plan.is_empty

    @property
    def eliminated_amount(self) -> Decimal:
        """Total pair amount eliminated."""
        return self.elimination_plan.total_amount

    @property
    def balance_amount(self) -> Decimal:
        """Part of the elimination that removes receivable/payable balances."""
        return self.elimination_plan.balance_amount

    @property
    def dividend_amount(self) -> Decimal:
        """Part of the elimination that removes dividend pairs."""
        return self.elimination_plan.dividend_amount


def prepare_consolidation(
    session: Session,
    group_id: UUID,
    period: str,
    *,
    tolerance: Decimal = translation_service.ZERO,
    apply_eliminations: bool = True,
) -> ConsolidationResult:
    """Validate intercompany, translate the group, and eliminate reconciled pairs.

    Args:
        session: Caller-owned session; this function never commits.
        group_id: Reporting group to consolidate.
        period: ``YYYY-MM`` period.
        tolerance: Accepted difference per entity pair (default: exact).
        apply_eliminations: When ``False`` the plan is built but no row is
            flagged, which gives a safe preview of the elimination.

    Raises:
        ValueError: When a pair is unbalanced (consolidation is blocked), the
            group has no active member, or a required rate is missing.
    """
    _, period_end = translation_service.period_bounds(period)
    entries = intercompany_service.load_entries(session, group_id, period_end)
    report = intercompany_service.build_reconciliation(
        group_id,
        entries,
        as_of_date=period_end,
        tolerance=tolerance,
    )
    # Gate first: no translation query runs while a difference exists.
    report.assert_reconciled(
        intercompany_service.load_entity_labels(session, entries)
    )

    translation = translation_service.translate_group(session, group_id, period)
    plan = intercompany_service.build_elimination_plan(report, entries)

    eliminated = 0
    if apply_eliminations and not plan.is_empty:
        eliminated = intercompany_service.mark_eliminated(
            session,
            plan.transaction_ids,
            datetime.now(timezone.utc),
        )

    return ConsolidationResult(
        group_id=group_id,
        period=period,
        translation=translation,
        reconciliation=report,
        elimination_plan=plan,
        eliminated_transactions=eliminated,
    )


from modules.consolidation.psak65_service import (  # noqa: E402
    ConsolidatedStatement,
    GoodwillRecord,
    GroupGoodwill,
    GroupNci,
    NciRecord,
    build_consolidated_statement,
    calculate_goodwill,
    calculate_group_goodwill,
    calculate_group_nci,
    calculate_nci,
)

__all__ = [
    "ConsolidationResult",
    "ConsolidatedStatement",
    "GoodwillRecord",
    "GroupGoodwill",
    "GroupNci",
    "NciRecord",
    "build_consolidated_statement",
    "calculate_goodwill",
    "calculate_group_goodwill",
    "calculate_group_nci",
    "calculate_nci",
    "prepare_consolidation",
]
