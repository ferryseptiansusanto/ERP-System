"""PSAK 65 consolidation: NCI, goodwill, and consolidated statements.

The engine builds on the translated group result
(:func:`modules.consolidation.translation_service.translate_group`) and the
intercompany reconciliation plan. It adds the two PSAK 65 adjustments that the
translation engine deliberately leaves out:

1. **NCI** — when effective ownership is below 100 %, the non-controlling
   owners share the subsidiary's profit and net assets:
   ``nci_pct = 100 - effective_pct``.
2. **Goodwill** — at consolidation level only:
   ``goodwill = purchase_price - net_assets_fair_value x ownership_pct / 100``.
   A negative result is a bargain purchase gain, not goodwill.

Both calculations are persisted in ``nci_calculations`` and ``goodwills`` so a
closed period keeps its figures, and the consolidated statement presents them
next to the translated balance sheet, income statement, and intercompany
elimination.

Presentation assumptions
------------------------
* The group uses one shared chart of accounts; account codes are the join key.
* Acquisition amounts and the `net_assets_fair_value` are already in the group's
  reporting currency (the schema has no currency column on ``acquisitions``).
* The translated balances are aggregated at 100 %; NCI is a *split* of the
  resulting equity, not an extra line added on top of it.
* Goodwill is presented as a consolidation asset. The formal acquisition
  elimination journal (investment vs. net assets) is a later posting step, so
  :attr:`ConsolidatedBalanceSheet.balance_difference` exposes the remaining
  acquisition effect instead of hiding it.

All money is :class:`~decimal.Decimal` with 4 decimals; percentages use 3
decimals. ``float`` is never used. The functions receive a caller-owned
``Session`` and never commit.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Mapping, Optional, Sequence, Tuple
from uuid import UUID

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from model.accounting import ChartOfAccounts
from model.base import AccountType
from model.company import Company
from model.consolidation import Acquisition, Goodwill, NciCalculation
from model.group import GroupMembership, ReportingGroup
from modules.consolidation import translation_service
from modules.group import group_service
from modules.intercompany import intercompany_service

HUNDRED = group_service.HUNDRED
ZERO_MONEY = translation_service.ZERO

#: Pseudo account codes used only in the presented statement.
GOODWILL_LINE = "GOODWILL"
INTERCOMPANY_ELIMINATION_LINE = "INTERCOMPANY_ELIMINATION"
INTERCOMPANY_DIVIDEND_LINE = "INTERCOMPANY_DIVIDEND_ELIMINATION"
CURRENT_EARNINGS_LINE = "CURRENT_EARNINGS"

#: Closing period shape shared by every consolidation table.
PERIOD_PATTERN = re.compile(r"^[0-9]{4}-(0[1-9]|1[0-2])$")


def validate_period(period: str) -> str:
    """Return a strict ``YYYY-MM`` period.

    Raises:
        ValueError: When the period is malformed.
    """
    raw = (period or "").strip()
    if not PERIOD_PATTERN.match(raw):
        raise ValueError(
            "Periode harus dalam format YYYY-MM (mis. 2026-03)."
        )
    translation_service.period_bounds(raw)
    return raw


# ----------------------------------------------------------------------
# NCI
# ----------------------------------------------------------------------
@dataclass(frozen=True)
class NciAmounts:
    """The pure NCI split of one entity's profit and net assets."""

    effective_pct: Decimal
    nci_pct: Decimal
    nci_profit_share: Decimal
    nci_equity_share: Decimal


@dataclass(frozen=True)
class NciRecord:
    """NCI of one member entity for one period."""

    group_id: UUID
    entity_id: UUID
    entity_code: str
    entity_name: str
    period: str
    effective_pct: Decimal
    nci_pct: Decimal
    net_profit: Decimal
    equity: Decimal
    nci_profit_share: Decimal
    nci_equity_share: Decimal


@dataclass(frozen=True)
class GroupNci:
    """Every non-wholly-owned member of a group for one period."""

    group_id: UUID
    period: str
    members: Tuple[NciRecord, ...] = ()
    total_profit_share: Decimal = ZERO_MONEY
    total_equity_share: Decimal = ZERO_MONEY

    @property
    def member_count(self) -> int:
        """Number of entities that carry a non-controlling interest."""
        return len(self.members)

    @property
    def has_nci(self) -> bool:
        """True when at least one member is not wholly owned."""
        return bool(self.members)


# ----------------------------------------------------------------------
# Goodwill
# ----------------------------------------------------------------------
@dataclass(frozen=True)
class GoodwillAmounts:
    """The pure goodwill calculation for one acquisition."""

    purchase_price: Decimal
    net_assets_fair_value: Decimal
    ownership_pct: Decimal
    goodwill_amount: Decimal
    bargain_gain: Decimal

    @property
    def is_bargain_purchase(self) -> bool:
        """True when the price is below the acquired share of net assets."""
        return self.bargain_gain > ZERO_MONEY


@dataclass(frozen=True)
class GoodwillRecord:
    """Goodwill (or bargain gain) of one acquisition inside a group."""

    acquisition_id: UUID
    group_id: UUID
    acquirer_entity_id: UUID
    acquired_entity_id: UUID
    acquisition_date: date
    purchase_price: Decimal
    net_assets_fair_value: Decimal
    ownership_pct: Decimal
    goodwill_amount: Decimal
    bargain_gain: Decimal
    accumulated_impairment: Decimal
    carrying_amount: Decimal
    persisted: bool = False


@dataclass(frozen=True)
class GroupGoodwill:
    """All acquisitions inside a group that affect the period."""

    group_id: UUID
    period: str
    records: Tuple[GoodwillRecord, ...] = ()
    total_carrying: Decimal = ZERO_MONEY
    total_bargain_gain: Decimal = ZERO_MONEY

    @property
    def count(self) -> int:
        """Number of acquisitions examined."""
        return len(self.records)


# ----------------------------------------------------------------------
# Consolidated statement
# ----------------------------------------------------------------------
@dataclass(frozen=True)
class StatementLine:
    """One presented line in a consolidated statement."""

    code: str
    name: str
    amount: Decimal


@dataclass(frozen=True)
class ConsolidatedBalanceSheet:
    """Consolidated balance sheet with NCI and goodwill presentation."""

    assets: Tuple[StatementLine, ...] = ()
    liabilities: Tuple[StatementLine, ...] = ()
    equity: Tuple[StatementLine, ...] = ()
    total_assets: Decimal = ZERO_MONEY
    total_liabilities: Decimal = ZERO_MONEY
    total_equity: Decimal = ZERO_MONEY
    goodwill_amount: Decimal = ZERO_MONEY
    non_controlling_interest: Decimal = ZERO_MONEY
    equity_attributable_to_owners: Decimal = ZERO_MONEY
    #: Assets - liabilities - equity. Zero for a clean translation; a positive
    #: value is the goodwill that still awaits the acquisition elimination
    #: journal (investment vs. net assets).
    balance_difference: Decimal = ZERO_MONEY


@dataclass(frozen=True)
class ConsolidatedIncomeStatement:
    """Consolidated profit and loss with the owners/NCI split."""

    revenue: Tuple[StatementLine, ...] = ()
    expenses: Tuple[StatementLine, ...] = ()
    total_revenue: Decimal = ZERO_MONEY
    total_expense: Decimal = ZERO_MONEY
    net_income: Decimal = ZERO_MONEY
    net_income_attributable_to_owners: Decimal = ZERO_MONEY
    net_income_attributable_to_nci: Decimal = ZERO_MONEY


@dataclass(frozen=True)
class ConsolidatedStatement:
    """PSAK 65 consolidated statement for one group and period."""

    group_id: UUID
    period: str
    reporting_currency: str
    translation: translation_service.GroupTranslation
    nci: GroupNci
    goodwill: GroupGoodwill
    elimination_plan: intercompany_service.EliminationPlan
    balance_sheet: ConsolidatedBalanceSheet
    income_statement: ConsolidatedIncomeStatement
    reconciled: bool = True

    @property
    def member_count(self) -> int:
        """Number of member entities consolidated."""
        return self.translation.member_count


# ----------------------------------------------------------------------
# Pure calculation
# ----------------------------------------------------------------------
def calculate_nci_amounts(
    effective_pct: Decimal,
    net_profit: Decimal,
    equity: Decimal,
) -> NciAmounts:
    """Split one entity's profit and net assets between owners and NCI.

    ``nci_pct = 100 - effective_pct``. A 100 % owned entity yields zero shares,
    which the caller can skip when persisting.

    Raises:
        ValueError: When the effective percentage lies outside 0-100.
    """
    effective = group_service.quantize_pct(Decimal(effective_pct))
    if effective < group_service.ZERO or effective > HUNDRED:
        raise ValueError(
            f"Kepemilikan efektif {effective} berada di luar rentang 0-100%."
        )
    nci_pct = group_service.quantize_pct(HUNDRED - effective)
    profit = translation_service.quantize_money(Decimal(net_profit))
    net_assets = translation_service.quantize_money(Decimal(equity))
    return NciAmounts(
        effective_pct=effective,
        nci_pct=nci_pct,
        nci_profit_share=translation_service.quantize_money(
            profit * nci_pct / HUNDRED
        ),
        nci_equity_share=translation_service.quantize_money(
            net_assets * nci_pct / HUNDRED
        ),
    )


def calculate_goodwill_amounts(
    purchase_price: Decimal,
    net_assets_fair_value: Decimal,
    ownership_pct: Decimal,
) -> GoodwillAmounts:
    """Calculate goodwill (or a bargain purchase gain) from an acquisition.

    ``goodwill = purchase_price - net_assets_fair_value x ownership_pct / 100``.
    A negative difference is returned as ``bargain_gain`` with zero goodwill,
    because PSAK 65 recognises it in profit or loss after reassessing the fair
    values.

    Raises:
        ValueError: When an amount is negative or the percentage is invalid.
    """
    price = translation_service.quantize_money(Decimal(purchase_price))
    net_assets = translation_service.quantize_money(
        Decimal(net_assets_fair_value)
    )
    pct = group_service.quantize_pct(Decimal(ownership_pct))
    if price < ZERO_MONEY or net_assets < ZERO_MONEY:
        raise ValueError("Harga akuisisi dan nilai wajar aset neto tidak boleh negatif.")
    if pct <= group_service.ZERO or pct > HUNDRED:
        raise ValueError("Persentase kepemilikan akuisisi harus di antara 0 dan 100%.")

    acquired_share = translation_service.quantize_money(
        net_assets * pct / HUNDRED
    )
    difference = translation_service.quantize_money(price - acquired_share)
    return GoodwillAmounts(
        purchase_price=price,
        net_assets_fair_value=net_assets,
        ownership_pct=pct,
        goodwill_amount=difference if difference > ZERO_MONEY else ZERO_MONEY,
        bargain_gain=-difference if difference < ZERO_MONEY else ZERO_MONEY,
    )


# ----------------------------------------------------------------------
# Loaders
# ----------------------------------------------------------------------
def _load_group(session: Session, group_id: UUID) -> ReportingGroup:
    """Return an active reporting group or raise a user-facing error."""
    # scope-exempt: grup konsolidasi global (tanpa company_id/branch_id); akses
    # dikontrol katalog permission grup.
    group = session.get(ReportingGroup, group_id)
    if group is None or not group.is_active:
        raise ValueError("Grup konsolidasi tidak ditemukan atau tidak aktif.")
    return group


def _period_memberships(
    session: Session, group_id: UUID, period: str
) -> Tuple[GroupMembership, ...]:
    """Membership rows that overlap the period."""
    period = validate_period(period)
    start, end = translation_service.period_bounds(period)
    stmt = (
        select(GroupMembership)
        .where(
            GroupMembership.group_id == group_id,
            GroupMembership.is_active.is_(True),
            GroupMembership.effective_from <= end,
            or_(
                GroupMembership.effective_to.is_(None),
                GroupMembership.effective_to >= start,
            ),
        )
        .order_by(GroupMembership.effective_from)
    )
    return tuple(session.scalars(stmt).all())


def _latest_membership(
    rows: Tuple[GroupMembership, ...], target_entity_id: UUID
) -> Optional[GroupMembership]:
    """Newest membership row for one entity (``None`` when absent)."""
    latest: Optional[GroupMembership] = None
    for row in rows:
        if row.entity_id != target_entity_id:
            continue
        if latest is None or row.effective_from > latest.effective_from:
            latest = row
    return latest


def _effective_pct(
    session: Session,
    group_id: UUID,
    period: str,
    target_entity_id: UUID,
    membership: Optional[GroupMembership],
) -> Decimal:
    """Effective group ownership of one member for the period."""
    if membership is None:
        raise ValueError(
            f"Keanggotaan entitas {target_entity_id} pada grup tidak ditemukan."
        )
    if membership.parent_entity_id is None:
        return group_service.quantize_pct(membership.ownership_pct)

    _, period_end = translation_service.period_bounds(period)
    effective = group_service.calculate_effective_ownership(
        session, group_id, target_entity_id, period_end
    )
    if effective == group_service.ZERO:
        raise ValueError(
            f"Kepemilikan efektif entitas {target_entity_id} tidak dapat "
            "dihitung; periksa rantai group_memberships."
        )
    return effective


def _account_metadata(
    session: Session, codes: Sequence[str]
) -> dict:
    """Map account code to ``(name, account_type)`` for presentation."""
    wanted = tuple(sorted({code for code in codes if code}))
    if not wanted:
        return {}
    # scope-exempt: konsolidasi lintas entitas memakai kode akun grup bersama;
    # akses dikontrol permission grup dan keanggotaan.
    rows = session.execute(
        select(
            ChartOfAccounts.code,
            ChartOfAccounts.name,
            ChartOfAccounts.account_type,
        )
        .where(ChartOfAccounts.code.in_(wanted))
        .order_by(ChartOfAccounts.code)
    ).all()
    metadata: dict = {}
    for code, name, account_type in rows:
        metadata.setdefault(code, (name, account_type))
    return metadata


# ----------------------------------------------------------------------
# NCI calculation + persistence
# ----------------------------------------------------------------------
def _pending_nci(
    session: Session, group_id: UUID, target_entity_id: UUID, period: str
) -> Optional[NciCalculation]:
    """Return an unflushed NCI row matching the natural key."""
    for record in list(session.new) + list(session.dirty):
        if not isinstance(record, NciCalculation):
            continue
        if (
            record.group_id == group_id
            and record.entity_id == target_entity_id
            and record.period == period
        ):
            return record
    return None


def _existing_nci(
    session: Session, group_id: UUID, target_entity_id: UUID, period: str
) -> Optional[NciCalculation]:
    """Return the NCI row from the unit of work or the database."""
    pending = _pending_nci(session, group_id, target_entity_id, period)
    if pending is not None:
        return pending
    return session.scalars(
        select(NciCalculation).where(
            NciCalculation.group_id == group_id,
            NciCalculation.entity_id == target_entity_id,
            NciCalculation.period == period,
        )
    ).first()


def _persist_nci(
    session: Session,
    group_id: UUID,
    target_entity_id: UUID,
    period: str,
    amounts: NciAmounts,
) -> bool:
    """Insert/update the NCI row; remove a stale row at 0 % NCI."""
    existing = _existing_nci(session, group_id, target_entity_id, period)
    if amounts.nci_pct == group_service.ZERO:
        if existing is not None:
            session.delete(existing)
        return False
    if existing is None:
        session.add(
            NciCalculation(
                group_id=group_id,
                entity_id=target_entity_id,
                period=period,
                nci_pct=amounts.nci_pct,
                nci_profit_share=amounts.nci_profit_share,
                nci_equity_share=amounts.nci_equity_share,
            )
        )
    else:
        existing.nci_pct = amounts.nci_pct
        existing.nci_profit_share = amounts.nci_profit_share
        existing.nci_equity_share = amounts.nci_equity_share
    return True


def calculate_nci(
    session: Session,
    group_id: UUID,
    target_entity_id: UUID,
    period: str,
    *,
    translation: Optional[translation_service.GroupTranslation] = None,
    persist: bool = True,
) -> NciRecord:
    """Calculate (and by default persist) NCI for one member entity.

    The effective ownership comes from ``group_memberships``; a root entity uses
    its own membership percentage, a held entity is walked through the ownership
    graph. ``nci_pct`` is zero for a wholly owned entity and no row is kept.

    ``equity`` is ``total_equity_with_reserve``: the translated equity plus the
    translation reserve, i.e. the entity's net assets.

    Raises:
        ValueError: When the group/member is missing, the period is invalid, or
            a required exchange rate is missing.
    """
    group = _load_group(session, group_id)
    period = validate_period(period)
    if translation is None:
        translation = translation_service.translate_group(
            session, group.id, period
        )
    member = translation.member(target_entity_id)
    if member is None:
        raise ValueError(
            f"Entitas {target_entity_id} bukan anggota aktif grup "
            f"'{group.code}' pada periode {period}."
        )

    memberships = _period_memberships(session, group.id, period)
    membership = _latest_membership(memberships, target_entity_id)
    effective = _effective_pct(
        session, group.id, period, target_entity_id, membership
    )
    equity = translation_service.quantize_money(
        member.result.total_equity_with_reserve
    )
    amounts = calculate_nci_amounts(
        effective, member.result.net_income, equity
    )
    if persist:
        _persist_nci(session, group.id, target_entity_id, period, amounts)

    return NciRecord(
        group_id=group.id,
        entity_id=target_entity_id,
        entity_code=member.entity_code,
        entity_name=member.entity_name,
        period=period,
        effective_pct=amounts.effective_pct,
        nci_pct=amounts.nci_pct,
        net_profit=member.result.net_income,
        equity=equity,
        nci_profit_share=amounts.nci_profit_share,
        nci_equity_share=amounts.nci_equity_share,
    )


def calculate_group_nci(
    session: Session,
    group_id: UUID,
    period: str,
    *,
    translation: Optional[translation_service.GroupTranslation] = None,
    persist: bool = True,
) -> GroupNci:
    """Calculate and persist NCI for every non-wholly-owned group member.

    A 100 % member produces no row (and an old row is removed), matching the
    rule "NCI dihitung jika effective_pct < 100".
    """
    group = _load_group(session, group_id)
    period = validate_period(period)
    if translation is None:
        translation = translation_service.translate_group(
            session, group.id, period
        )
    memberships = _period_memberships(session, group.id, period)
    records: list[NciRecord] = []
    total_profit = ZERO_MONEY
    total_equity = ZERO_MONEY

    for member in translation.members:
        membership = _latest_membership(memberships, member.entity_id)
        effective = _effective_pct(
            session, group.id, period, member.entity_id, membership
        )
        equity = translation_service.quantize_money(
            member.result.total_equity_with_reserve
        )
        amounts = calculate_nci_amounts(
            effective, member.result.net_income, equity
        )
        if persist:
            _persist_nci(session, group.id, member.entity_id, period, amounts)
        if amounts.nci_pct == group_service.ZERO:
            continue

        total_profit += amounts.nci_profit_share
        total_equity += amounts.nci_equity_share
        records.append(
            NciRecord(
                group_id=group.id,
                entity_id=member.entity_id,
                entity_code=member.entity_code,
                entity_name=member.entity_name,
                period=period,
                effective_pct=amounts.effective_pct,
                nci_pct=amounts.nci_pct,
                net_profit=member.result.net_income,
                equity=equity,
                nci_profit_share=amounts.nci_profit_share,
                nci_equity_share=amounts.nci_equity_share,
            )
        )

    return GroupNci(
        group_id=group.id,
        period=period,
        members=tuple(records),
        total_profit_share=translation_service.quantize_money(total_profit),
        total_equity_share=translation_service.quantize_money(total_equity),
    )


# ----------------------------------------------------------------------
# Goodwill calculation + persistence
# ----------------------------------------------------------------------
def _pending_goodwill(
    session: Session, acquisition_id: UUID, group_id: UUID
) -> Optional[Goodwill]:
    """Return an unflushed goodwill row matching its natural key."""
    for record in list(session.new) + list(session.dirty):
        if not isinstance(record, Goodwill):
            continue
        if (
            record.acquisition_id == acquisition_id
            and record.group_id == group_id
        ):
            return record
    return None


def _existing_goodwill(
    session: Session, acquisition_id: UUID, group_id: UUID
) -> Optional[Goodwill]:
    """Return the goodwill row from the unit of work or the database."""
    pending = _pending_goodwill(session, acquisition_id, group_id)
    if pending is not None:
        return pending
    return session.scalars(
        select(Goodwill).where(
            Goodwill.acquisition_id == acquisition_id,
            Goodwill.group_id == group_id,
        )
    ).first()


def _resolve_group_id(
    session: Session, acquisition: Acquisition, group_id: Optional[UUID]
) -> UUID:
    """Use the supplied group or infer it when the entity is in exactly one."""
    if group_id is not None:
        return group_id
    # scope-exempt: keanggotaan grup global; akses dikontrol permission grup.
    candidates = tuple(
        sorted(
            {
                row
                for row in session.scalars(
                    select(GroupMembership.group_id).where(
                        GroupMembership.entity_id
                        == acquisition.acquired_entity_id,
                        GroupMembership.is_active.is_(True),
                    )
                ).all()
            },
            key=str,
        )
    )
    if not candidates:
        raise ValueError(
            "Entitas yang diakuisisi belum menjadi anggota grup mana pun."
        )
    if len(candidates) > 1:
        raise ValueError(
            "Entitas yang diakuisisi berada di lebih dari satu grup; "
            "tentukan group_id secara eksplisit."
        )
    return candidates[0]


def calculate_goodwill(
    session: Session,
    acquisition_id: UUID,
    group_id: Optional[UUID] = None,
    *,
    persist: bool = True,
) -> GoodwillRecord:
    """Calculate (and by default persist) goodwill for one acquisition.

    ``group_id`` may be omitted when the acquired entity belongs to exactly one
    active group. A positive difference is stored in ``goodwills``; a negative
    difference is returned as ``bargain_gain`` and no goodwill row is kept.

    Raises:
        ValueError: When the acquisition/group is missing, the entity belongs to
            zero or several groups, or the acquisition amounts are invalid.
    """
    # scope-exempt: akuisisi adalah data konsolidasi global; akses dikontrol
    # permission grup.
    acquisition = session.get(Acquisition, acquisition_id)
    if acquisition is None:
        raise ValueError("Data akuisisi tidak ditemukan.")
    resolved_group_id = _resolve_group_id(session, acquisition, group_id)
    _load_group(session, resolved_group_id)

    amounts = calculate_goodwill_amounts(
        acquisition.purchase_price,
        acquisition.net_assets_fair_value,
        acquisition.ownership_pct,
    )
    existing = _existing_goodwill(
        session, acquisition.id, resolved_group_id
    )
    impairment = ZERO_MONEY
    persisted = False

    if amounts.goodwill_amount > ZERO_MONEY:
        if existing is None:
            if persist:
                session.add(
                    Goodwill(
                        acquisition_id=acquisition.id,
                        group_id=resolved_group_id,
                        initial_amount=amounts.goodwill_amount,
                        accumulated_impairment=ZERO_MONEY,
                    )
                )
                persisted = True
        else:
            impairment = min(
                Decimal(existing.accumulated_impairment),
                amounts.goodwill_amount,
            )
            if persist:
                existing.initial_amount = amounts.goodwill_amount
                existing.accumulated_impairment = impairment
                persisted = True
    elif persist and existing is not None:
        # The acquisition no longer produces goodwill (bargain purchase).
        session.delete(existing)

    carrying = translation_service.quantize_money(
        amounts.goodwill_amount - impairment
    )
    return GoodwillRecord(
        acquisition_id=acquisition.id,
        group_id=resolved_group_id,
        acquirer_entity_id=acquisition.acquirer_entity_id,
        acquired_entity_id=acquisition.acquired_entity_id,
        acquisition_date=acquisition.acquisition_date,
        purchase_price=amounts.purchase_price,
        net_assets_fair_value=amounts.net_assets_fair_value,
        ownership_pct=amounts.ownership_pct,
        goodwill_amount=amounts.goodwill_amount,
        bargain_gain=amounts.bargain_gain,
        accumulated_impairment=impairment,
        carrying_amount=carrying,
        persisted=persisted,
    )


def calculate_group_goodwill(
    session: Session,
    group_id: UUID,
    period: str,
    *,
    persist: bool = True,
) -> GroupGoodwill:
    """Calculate goodwill for every acquisition inside the group perimeter.

    Only acquisitions dated on or before the period end are included. The result
    is ordered by acquisition date so a report is stable.
    """
    group = _load_group(session, group_id)
    period = validate_period(period)
    _, period_end = translation_service.period_bounds(period)
    memberships = _period_memberships(session, group.id, period)
    entity_ids = tuple(
        sorted({row.entity_id for row in memberships}, key=str)
    )
    if not entity_ids:
        raise ValueError(
            f"Grup '{group.code}' belum punya anggota aktif pada periode {period}."
        )

    # scope-exempt: akuisisi dan keanggotaan konsolidasi bersifat global; akses
    # dikontrol permission grup.
    stmt = (
        select(Acquisition)
        .where(
            Acquisition.acquired_entity_id.in_(entity_ids),
            Acquisition.acquisition_date <= period_end,
        )
        .order_by(Acquisition.acquisition_date, Acquisition.id)
    )
    acquisitions = tuple(session.scalars(stmt).all())

    records: list[GoodwillRecord] = []
    total_carrying = ZERO_MONEY
    total_bargain = ZERO_MONEY
    for acquisition in acquisitions:
        record = calculate_goodwill(
            session, acquisition.id, group.id, persist=persist
        )
        records.append(record)
        total_carrying += record.carrying_amount
        total_bargain += record.bargain_gain

    return GroupGoodwill(
        group_id=group.id,
        period=period,
        records=tuple(records),
        total_carrying=translation_service.quantize_money(total_carrying),
        total_bargain_gain=translation_service.quantize_money(total_bargain),
    )


# ----------------------------------------------------------------------
# Consolidated statement
# ----------------------------------------------------------------------
def _line_name(
    code: str, metadata: Mapping[str, Tuple[str, Optional[AccountType]]]
) -> str:
    """Return the account name, with a label for pseudo accounts."""
    if code == translation_service.TRANSLATION_RESERVE_ACCOUNT:
        return "Cadangan translasi"
    name = metadata.get(code, (code, None))[0]
    return name or code


def build_statement_from_components(
    group_id: UUID,
    period: str,
    translation: translation_service.GroupTranslation,
    nci: GroupNci,
    goodwill: GroupGoodwill,
    elimination_plan: intercompany_service.EliminationPlan,
    account_metadata: Mapping[str, Tuple[str, Optional[AccountType]]],
) -> ConsolidatedStatement:
    """Assemble the PSAK 65 statement from already calculated components.

    Pure function: no database access, which keeps the presentation rules
    unit-testable. Assets and liabilities are split with the account metadata,
    intercompany balances are removed symmetrically, goodwill is added as a
    consolidation asset, and NCI is presented as a split of total equity.
    """
    asset_lines: list[StatementLine] = []
    liability_lines: list[StatementLine] = []
    for code in sorted(translation.balance_sheet):
        amount = translation_service.quantize_money(
            Decimal(translation.balance_sheet[code])
        )
        line = StatementLine(code, _line_name(code, account_metadata), amount)
        account_type = account_metadata.get(code, (code, None))[1]
        if account_type == AccountType.LIABILITY:
            liability_lines.append(line)
        else:
            # Assets are the default; an unknown code must never disappear.
            asset_lines.append(line)

    eliminated_balance = translation_service.quantize_money(
        elimination_plan.balance_amount
    )
    if eliminated_balance > ZERO_MONEY:
        asset_lines.append(
            StatementLine(
                INTERCOMPANY_ELIMINATION_LINE,
                "Eliminasi saldo intercompany",
                -eliminated_balance,
            )
        )
        liability_lines.append(
            StatementLine(
                INTERCOMPANY_ELIMINATION_LINE,
                "Eliminasi saldo intercompany",
                -eliminated_balance,
            )
        )

    if goodwill.total_carrying > ZERO_MONEY:
        asset_lines.append(
            StatementLine(GOODWILL_LINE, "Goodwill", goodwill.total_carrying)
        )

    equity_lines: list[StatementLine] = []
    for code in sorted(translation.equity):
        amount = translation_service.quantize_money(
            Decimal(translation.equity[code])
        )
        equity_lines.append(
            StatementLine(code, _line_name(code, account_metadata), amount)
        )
    # ``translation_reserve`` is the balancing gap between net assets and the
    # equity accounts; when the books are not closed it also contains the
    # period's profit. Split that profit back out so it is not double counted.
    true_reserve = translation_service.quantize_money(
        translation.translation_reserve - translation.net_income
    )
    if true_reserve != ZERO_MONEY:
        equity_lines.append(
            StatementLine(
                translation_service.TRANSLATION_RESERVE_ACCOUNT,
                "Cadangan translasi",
                true_reserve,
            )
        )
    if translation.net_income != ZERO_MONEY:
        equity_lines.append(
            StatementLine(
                CURRENT_EARNINGS_LINE,
                "Laba (rugi) periode berjalan",
                translation.net_income,
            )
        )

    revenue_lines: list[StatementLine] = []
    expense_lines: list[StatementLine] = []
    for code in sorted(translation.income_statement):
        amount = translation_service.quantize_money(
            Decimal(translation.income_statement[code])
        )
        line = StatementLine(code, _line_name(code, account_metadata), amount)
        account_type = account_metadata.get(code, (code, None))[1]
        if account_type == AccountType.EXPENSE:
            expense_lines.append(line)
        else:
            revenue_lines.append(line)

    eliminated_dividend = translation_service.quantize_money(
        elimination_plan.dividend_amount
    )
    if eliminated_dividend > ZERO_MONEY:
        revenue_lines.append(
            StatementLine(
                INTERCOMPANY_DIVIDEND_LINE,
                "Eliminasi pendapatan dividen intercompany",
                -eliminated_dividend,
            )
        )

    total_assets = translation_service.quantize_money(
        sum((line.amount for line in asset_lines), ZERO_MONEY)
    )
    total_liabilities = translation_service.quantize_money(
        sum((line.amount for line in liability_lines), ZERO_MONEY)
    )
    total_equity = translation_service.quantize_money(
        sum((line.amount for line in equity_lines), ZERO_MONEY)
    )
    total_revenue = translation_service.quantize_money(
        sum((line.amount for line in revenue_lines), ZERO_MONEY)
    )
    total_expense = translation_service.quantize_money(
        sum((line.amount for line in expense_lines), ZERO_MONEY)
    )
    net_income = translation_service.quantize_money(
        total_revenue - total_expense
    )
    nci_profit = nci.total_profit_share
    nci_equity = nci.total_equity_share

    balance_sheet = ConsolidatedBalanceSheet(
        assets=tuple(asset_lines),
        liabilities=tuple(liability_lines),
        equity=tuple(equity_lines),
        total_assets=total_assets,
        total_liabilities=total_liabilities,
        total_equity=total_equity,
        goodwill_amount=goodwill.total_carrying,
        non_controlling_interest=nci_equity,
        equity_attributable_to_owners=translation_service.quantize_money(
            total_equity - nci_equity
        ),
        balance_difference=translation_service.quantize_money(
            total_assets - total_liabilities - total_equity
        ),
    )
    income_statement = ConsolidatedIncomeStatement(
        revenue=tuple(revenue_lines),
        expenses=tuple(expense_lines),
        total_revenue=total_revenue,
        total_expense=total_expense,
        net_income=net_income,
        net_income_attributable_to_owners=translation_service.quantize_money(
            net_income - nci_profit
        ),
        net_income_attributable_to_nci=nci_profit,
    )
    return ConsolidatedStatement(
        group_id=group_id,
        period=period,
        reporting_currency=translation.reporting_currency,
        translation=translation,
        nci=nci,
        goodwill=goodwill,
        elimination_plan=elimination_plan,
        balance_sheet=balance_sheet,
        income_statement=income_statement,
    )


# ----------------------------------------------------------------------
# Orchestration
# ----------------------------------------------------------------------
def build_consolidated_statement(
    session: Session,
    group_id: UUID,
    period: str,
    *,
    tolerance: Decimal = ZERO_MONEY,
    persist: bool = True,
) -> ConsolidatedStatement:
    """Build the PSAK 65 consolidated statement for a group and period.

    The intercompany reconciliation gate runs first, exactly like the closing
    pipeline; an unresolved difference blocks the report. NCI and goodwill are
    calculated (and persisted by default) before the statement is assembled.

    Args:
        session: Caller-owned session; the function never commits.
        group_id: Reporting group.
        period: ``YYYY-MM`` period.
        tolerance: Accepted intercompany difference per entity pair.
        persist: When ``False`` the report is read-only (no NCI/goodwill rows).

    Raises:
        ValueError: When the group is missing, a member has no active
            membership, the intercompany reconciliation is unbalanced, or a
            required exchange rate is missing.
    """
    group = _load_group(session, group_id)
    period = validate_period(period)
    _, period_end = translation_service.period_bounds(period)

    entries = intercompany_service.load_entries(session, group.id, period_end)
    report = intercompany_service.build_reconciliation(
        group.id,
        entries,
        as_of_date=period_end,
        tolerance=tolerance,
    )
    report.assert_reconciled(
        intercompany_service.load_entity_labels(session, entries)
    )

    translation = translation_service.translate_group(
        session, group.id, period
    )
    elimination_plan = intercompany_service.build_elimination_plan(
        report, entries
    )
    nci = calculate_group_nci(
        session,
        group.id,
        period,
        translation=translation,
        persist=persist,
    )
    goodwill = calculate_group_goodwill(
        session, group.id, period, persist=persist
    )
    codes = (
        set(translation.balance_sheet)
        | set(translation.income_statement)
        | set(translation.equity_section)
    )
    metadata = _account_metadata(session, tuple(codes))
    return build_statement_from_components(
        group.id,
        period,
        translation,
        nci,
        goodwill,
        elimination_plan,
        metadata,
    )


__all__ = [
    "CURRENT_EARNINGS_LINE",
    "ConsolidatedBalanceSheet",
    "ConsolidatedIncomeStatement",
    "ConsolidatedStatement",
    "GOODWILL_LINE",
    "GoodwillAmounts",
    "GoodwillRecord",
    "GroupGoodwill",
    "GroupNci",
    "HUNDRED",
    "INTERCOMPANY_DIVIDEND_LINE",
    "INTERCOMPANY_ELIMINATION_LINE",
    "NciAmounts",
    "NciRecord",
    "PERIOD_PATTERN",
    "StatementLine",
    "build_consolidated_statement",
    "build_statement_from_components",
    "calculate_goodwill",
    "calculate_goodwill_amounts",
    "calculate_group_goodwill",
    "calculate_group_nci",
    "calculate_nci",
    "calculate_nci_amounts",
    "validate_period",
]
