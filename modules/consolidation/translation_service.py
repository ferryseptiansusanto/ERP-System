"""Multi-currency translation engine (``21-multi-currency.md``).

The engine answers one question: *what is this entity's trial balance worth in
the group's reporting currency?* It translates each account family with the rate
the standard prescribes and puts the leftover difference where it belongs.

Rate selection
--------------
* assets and liabilities -> ``CLOSING`` (period end),
* revenue and expenses   -> ``AVERAGE`` (the period),
* equity                 -> ``HISTORICAL`` (its own date).

The difference between translated assets, liabilities and equity is the
**translation reserve**: it is reported separately in equity and never in profit
and loss (:func:`calculate_translation_reserve`).

Every amount is :class:`~decimal.Decimal`; the money quantum is ``0.0001`` and the
rate quantum ``0.000001``, matching ``Numeric(18, 4)`` / ``Numeric(18, 6)``.
``float`` is never used.

Two layers
----------
Pure functions (:func:`translate_account_balances`,
:func:`calculate_translation_reserve`, :func:`convert_amount`) take values and a
:class:`RateSet`, so they are unit-testable without a database. The
``session``-taking functions are thin loaders that run the queries and hand the
numbers to the pure layer. Consolidation reads span companies by design (entity
and group are explicit arguments), so they are not branch-scoped; access is
decided by the module permission and group membership.
"""

from __future__ import annotations

from calendar import monthrange
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal
from typing import Dict, Iterable, Optional, Sequence
from uuid import UUID

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from model.accounting import ChartOfAccounts, JournalEntry, JournalEntryLine
from model.base import AccountType, DocumentStatus, TranslationType
from model.company import Company
from model.consolidation import ExchangeRate
from model.group import GroupMembership, ReportingGroup

#: Money precision shared with ``Numeric(18, 4)``.
MONEY_QUANTUM = Decimal("0.0001")
#: Rate precision shared with ``Numeric(18, 6)``.
RATE_QUANTUM = Decimal("0.000001")
ONE = Decimal("1")
ZERO = Decimal("0.0000")

#: Which rate family translates which account family.
RATE_BY_ACCOUNT_TYPE = {
    AccountType.ASSET: TranslationType.CLOSING,
    AccountType.LIABILITY: TranslationType.CLOSING,
    AccountType.EQUITY: TranslationType.HISTORICAL,
    AccountType.REVENUE: TranslationType.AVERAGE,
    AccountType.EXPENSE: TranslationType.AVERAGE,
}

#: Account types whose normal balance is a debit.
DEBIT_NORMAL_TYPES = frozenset({AccountType.ASSET, AccountType.EXPENSE})


# ----------------------------------------------------------------------
# Rounding helpers
# ----------------------------------------------------------------------
def quantize_money(value: Decimal) -> Decimal:
    """Round an amount to the 4 decimals the database stores."""
    return Decimal(value).quantize(MONEY_QUANTUM, rounding=ROUND_HALF_UP)


def quantize_rate(value: Decimal) -> Decimal:
    """Round a rate to the 6 decimals the database stores."""
    return Decimal(value).quantize(RATE_QUANTUM, rounding=ROUND_HALF_UP)


def period_bounds(period: str) -> tuple[date, date]:
    """Return the first and last day of a ``YYYY-MM`` period.

    Raises:
        ValueError: When ``period`` is not a ``YYYY-MM`` string.
    """
    raw = (period or "").strip()
    try:
        start = datetime.strptime(raw, "%Y-%m").date().replace(day=1)
    except ValueError as exc:
        raise ValueError(
            "Periode harus dalam format YYYY-MM (mis. 2026-03)."
        ) from exc
    last_day = monthrange(start.year, start.month)[1]
    return start, start.replace(day=last_day)


def period_end(period: str) -> date:
    """Last calendar day of a ``YYYY-MM`` period."""
    return period_bounds(period)[1]


def as_rate_type(value: "TranslationType | str") -> TranslationType:
    """Normalise an enum member or its text form.

    Raises:
        ValueError: When the value is not CLOSING, AVERAGE, or HISTORICAL.
    """
    if isinstance(value, TranslationType):
        return value
    try:
        return TranslationType(str(value).strip().upper())
    except ValueError as exc:
        raise ValueError(
            "Jenis kurs harus CLOSING, AVERAGE, atau HISTORICAL."
        ) from exc


# ----------------------------------------------------------------------
# Values handed between the pure layer and the callers
# ----------------------------------------------------------------------
@dataclass(frozen=True)
class RateSet:
    """One rate per translation purpose for a single currency pair."""

    closing: Decimal = ONE
    average: Decimal = ONE
    historical: Decimal = ONE

    def for_type(self, rate_type: TranslationType) -> Decimal:
        """Return the rate that belongs to ``rate_type``."""
        mapping = {
            TranslationType.CLOSING: self.closing,
            TranslationType.AVERAGE: self.average,
            TranslationType.HISTORICAL: self.historical,
        }
        return mapping[as_rate_type(rate_type)]

    def for_account_type(self, account_type: AccountType) -> Decimal:
        """Return the rate that translates ``account_type``.

        Raises:
            ValueError: When the account type has no translation rule.
        """
        try:
            rate_type = RATE_BY_ACCOUNT_TYPE[account_type]
        except KeyError as exc:
            raise ValueError(
                f"Tipe akun {account_type!r} tidak punya aturan translasi."
            ) from exc
        return self.for_type(rate_type)

    def as_dict(self) -> Dict[str, Decimal]:
        """Serialisable ``{rate_type: rate}`` snapshot."""
        return {
            rate_type.value: self.for_type(rate_type)
            for rate_type in TranslationType
        }


@dataclass(frozen=True)
class AccountBalance:
    """One account's normal balance in the entity's functional currency."""

    account_code: str
    account_name: str
    account_type: AccountType
    balance: Decimal


@dataclass(frozen=True)
class TranslationResult:
    """A translated trial balance plus the reserve it produces."""

    entity_id: Optional[UUID]
    entity_currency: str
    reporting_currency: str
    period: str
    rates: RateSet
    balance_sheet: Dict[str, Decimal]
    income_statement: Dict[str, Decimal]
    equity: Dict[str, Decimal]
    total_assets: Decimal
    total_liabilities: Decimal
    total_equity: Decimal
    total_revenue: Decimal
    total_expense: Decimal
    translation_reserve: Decimal

    @property
    def is_identity(self) -> bool:
        """True when no translation was needed (functional = reporting)."""
        return self.entity_currency == self.reporting_currency

    @property
    def net_income(self) -> Decimal:
        """Translated profit for the period (revenue minus expense)."""
        return quantize_money(self.total_revenue - self.total_expense)

    @property
    def total_equity_with_reserve(self) -> Decimal:
        """Equity accounts plus the translation reserve."""
        return quantize_money(self.total_equity + self.translation_reserve)

    @property
    def balance_difference(self) -> Decimal:
        """Assets - liabilities - equity including the reserve.

        Zero for a balanced trial balance; the caller can use it as an integrity
        check before feeding the numbers into consolidation.
        """
        return quantize_money(
            self.total_assets
            - self.total_liabilities
            - self.total_equity_with_reserve
        )


# ----------------------------------------------------------------------
# Pure translation
# ----------------------------------------------------------------------
def convert_amount(amount: Decimal, rate: Decimal) -> Decimal:
    """Translate ``amount`` with ``rate`` and round to money precision."""
    return quantize_money(Decimal(amount) * Decimal(rate))


def calculate_translation_reserve(
    translated_assets: Decimal,
    translated_liabilities: Decimal,
    translated_equity: Decimal,
) -> Decimal:
    """Return the translation difference that belongs to equity.

    ``21-multi-currency.md`` posts the gap between closing-rate assets and
    liabilities and historical-rate equity to a separate equity component. It is
    deliberately *not* sent to profit and loss.

    Callers should pass a trial balance whose current earnings are already in
    equity (i.e. after period closing); otherwise the gap also contains the
    period's profit.
    """
    return quantize_money(
        Decimal(translated_assets)
        - Decimal(translated_liabilities)
        - Decimal(translated_equity)
    )


def translate_account_balances(
    balances: Sequence[AccountBalance],
    rates: RateSet,
    *,
    target_entity_id: Optional[UUID] = None,
    entity_currency: str,
    reporting_currency: str,
    period: str,
) -> TranslationResult:
    """Translate a trial balance with the rate family of each account type.

    Assets and liabilities use the closing rate, equity the historical rate and
    profit-and-loss accounts the average rate. The difference between translated
    assets, liabilities and equity is returned as ``translation_reserve``.
    """
    balance_sheet: Dict[str, Decimal] = {}
    income_statement: Dict[str, Decimal] = {}
    equity: Dict[str, Decimal] = {}

    total_assets = ZERO
    total_liabilities = ZERO
    total_equity = ZERO
    total_revenue = ZERO
    total_expense = ZERO

    for row in balances:
        translated = convert_amount(
            row.balance, rates.for_account_type(row.account_type)
        )
        if row.account_type == AccountType.ASSET:
            balance_sheet[row.account_code] = quantize_money(
                balance_sheet.get(row.account_code, ZERO) + translated
            )
            total_assets += translated
        elif row.account_type == AccountType.LIABILITY:
            balance_sheet[row.account_code] = quantize_money(
                balance_sheet.get(row.account_code, ZERO) + translated
            )
            total_liabilities += translated
        elif row.account_type == AccountType.EQUITY:
            equity[row.account_code] = quantize_money(
                equity.get(row.account_code, ZERO) + translated
            )
            total_equity += translated
        elif row.account_type == AccountType.REVENUE:
            income_statement[row.account_code] = quantize_money(
                income_statement.get(row.account_code, ZERO) + translated
            )
            total_revenue += translated
        else:  # AccountType.EXPENSE
            income_statement[row.account_code] = quantize_money(
                income_statement.get(row.account_code, ZERO) + translated
            )
            total_expense += translated

    total_assets = quantize_money(total_assets)
    total_liabilities = quantize_money(total_liabilities)
    total_equity = quantize_money(total_equity)

    return TranslationResult(
        entity_id=target_entity_id,
        entity_currency=entity_currency,
        reporting_currency=reporting_currency,
        period=period,
        rates=rates,
        balance_sheet=balance_sheet,
        income_statement=income_statement,
        equity=equity,
        total_assets=total_assets,
        total_liabilities=total_liabilities,
        total_equity=total_equity,
        total_revenue=quantize_money(total_revenue),
        total_expense=quantize_money(total_expense),
        translation_reserve=calculate_translation_reserve(
            total_assets, total_liabilities, total_equity
        ),
    )


# ----------------------------------------------------------------------
# Loaders and queries (the only part that touches PostgreSQL)
# ----------------------------------------------------------------------
def get_rate(
    session: Session,
    from_currency: str,
    to_currency: str,
    rate_date: date,
    rate_type: "TranslationType | str",
) -> Decimal:
    """Return the stored rate for one pair, date, and purpose.

    A same-currency translation is always ``1`` and needs no row. A missing rate
    is a hard error with a user-facing message, never a silent fallback to
    another date or another rate family.

    Raises:
        ValueError: When the rate is missing or the currencies are invalid.
    """
    source = (from_currency or "").strip().upper()
    target = (to_currency or "").strip().upper()
    if len(source) != 3 or len(target) != 3:
        raise ValueError(
            "Mata uang harus 3 huruf sesuai ISO 4217 (mis. IDR, USD)."
        )
    if source == target:
        return ONE

    wanted = as_rate_type(rate_type)
    stmt = select(ExchangeRate.rate).where(
        ExchangeRate.from_currency == source,
        ExchangeRate.to_currency == target,
        ExchangeRate.rate_date == rate_date,
        ExchangeRate.rate_type == wanted,
    )
    rate = session.scalars(stmt).first()
    if rate is None:
        raise ValueError(
            f"Kurs {source}->{target} untuk {rate_date.isoformat()} "
            f"({wanted.value}) belum tersedia."
        )
    return quantize_rate(rate)


def get_rates(
    session: Session,
    from_currency: str,
    to_currency: str,
    rate_date: date,
    *,
    required: Optional[Iterable[TranslationType]] = None,
) -> RateSet:
    """Load the rate set of one pair for ``rate_date``.

    ``required`` limits the lookup to the families the trial balance actually
    needs, so an entity without equity accounts does not fail because no
    historical rate was entered. A missing required rate still raises.
    """
    if (from_currency or "").strip().upper() == (to_currency or "").strip().upper():
        return RateSet()
    wanted = (
        tuple(TranslationType)
        if required is None
        else tuple(dict.fromkeys(as_rate_type(item) for item in required))
    )
    values = {
        rate_type: get_rate(
            session, from_currency, to_currency, rate_date, rate_type
        )
        for rate_type in wanted
    }
    return RateSet(
        closing=values.get(TranslationType.CLOSING, ONE),
        average=values.get(TranslationType.AVERAGE, ONE),
        historical=values.get(TranslationType.HISTORICAL, ONE),
    )


def load_account_balances(
    session: Session, target_entity_id: UUID, period: str
) -> list[AccountBalance]:
    """Return each account's normal balance for one entity and period.

    Only entries that are no longer ``DRAFT`` count. Assets and expenses are
    debit-normal; liabilities, equity, and revenue are credit-normal, so every
    returned balance is positive when it is on its normal side. Accounts that
    net to zero are omitted.
    """
    start, end = period_bounds(period)
    debit = func.coalesce(func.sum(JournalEntryLine.debit), 0).label("debit")
    credit = func.coalesce(func.sum(JournalEntryLine.credit), 0).label("credit")
    stmt = (
        select(
            ChartOfAccounts.code,
            ChartOfAccounts.name,
            ChartOfAccounts.account_type,
            debit,
            credit,
        )
        .join(JournalEntryLine, JournalEntryLine.account_id == ChartOfAccounts.id)
        .join(JournalEntry, JournalEntry.id == JournalEntryLine.journal_entry_id)
        .where(
            JournalEntry.company_id == target_entity_id,
            JournalEntry.entry_date >= start,
            JournalEntry.entry_date <= end,
            JournalEntry.status != DocumentStatus.DRAFT,
            JournalEntry.is_active.is_(True),
            ChartOfAccounts.is_active.is_(True),
        )
        .group_by(
            ChartOfAccounts.code,
            ChartOfAccounts.name,
            ChartOfAccounts.account_type,
        )
        .order_by(ChartOfAccounts.code)
    )

    balances: list[AccountBalance] = []
    for code, name, account_type, total_debit, total_credit in session.execute(
        stmt
    ).all():
        if account_type in DEBIT_NORMAL_TYPES:
            balance = Decimal(total_debit or 0) - Decimal(total_credit or 0)
        else:
            balance = Decimal(total_credit or 0) - Decimal(total_debit or 0)
        if balance == 0:
            continue
        balances.append(
            AccountBalance(
                account_code=code,
                account_name=name,
                account_type=account_type,
                balance=quantize_money(balance),
            )
        )
    return balances


def translate_entity(
    session: Session, target_entity_id: UUID, group_id: UUID, period: str
) -> TranslationResult:
    """Translate one entity's trial balance into its group's currency.

    Raises:
        ValueError: When the entity, the group, the period, or a required rate
            is missing.
    """
    # scope-exempt: laporan konsolidasi lintas entitas; entitas/grup adalah
    # argumen domain dan akses dikontrol katalog permission + keanggotaan grup.
    entity = session.get(Company, target_entity_id)
    if entity is None:
        raise ValueError("Entitas tidak ditemukan.")
    group = session.get(ReportingGroup, group_id)
    if group is None:
        raise ValueError("Grup konsolidasi tidak ditemukan.")
    return _translate_loaded_entity(session, entity, group, period)


def _translate_loaded_entity(
    session: Session, entity: Company, group: ReportingGroup, period: str
) -> TranslationResult:
    """Translate an already-loaded company/group pair (no extra lookup)."""
    _, end = period_bounds(period)
    balances = load_account_balances(session, entity.id, period)
    required = {
        RATE_BY_ACCOUNT_TYPE[row.account_type]
        for row in balances
        if row.account_type in RATE_BY_ACCOUNT_TYPE
    }
    rates = get_rates(
        session,
        entity.currency_code,
        group.reporting_currency,
        end,
        required=required,
    )
    return translate_account_balances(
        balances,
        rates,
        target_entity_id=entity.id,
        entity_currency=entity.currency_code,
        reporting_currency=group.reporting_currency,
        period=period,
    )


#: Equity line that carries the translation reserve in the consolidated report.
TRANSLATION_RESERVE_ACCOUNT = "TRANSLATION_RESERVE"


@dataclass(frozen=True)
class EntityTranslation:
    """One group member's translated trial balance."""

    entity_id: UUID
    entity_code: str
    entity_name: str
    entity_currency: str
    result: TranslationResult

    @property
    def translation_reserve(self) -> Decimal:
        """Translation difference produced by this entity alone."""
        return self.result.translation_reserve


@dataclass(frozen=True)
class GroupTranslation:
    """Consolidated translation of every member entity of one group.

    ``equity`` holds the account lines only; the translation difference is
    reported separately as :attr:`translation_reserve` and is added to the
    equity section by :attr:`equity_section` / :attr:`total_equity_with_reserve`
    (``21-multi-currency.md``: the difference goes to a separate equity
    component, never to profit and loss).
    """

    group_id: UUID
    reporting_currency: str
    period: str
    members: Tuple[EntityTranslation, ...] = ()
    balance_sheet: Dict[str, Decimal] = field(default_factory=dict)
    income_statement: Dict[str, Decimal] = field(default_factory=dict)
    equity: Dict[str, Decimal] = field(default_factory=dict)
    total_assets: Decimal = ZERO
    total_liabilities: Decimal = ZERO
    total_equity: Decimal = ZERO
    total_revenue: Decimal = ZERO
    total_expense: Decimal = ZERO
    translation_reserve: Decimal = ZERO

    @property
    def member_count(self) -> int:
        """Number of entities consolidated into this result."""
        return len(self.members)

    @property
    def net_income(self) -> Decimal:
        """Translated consolidated profit for the period."""
        return quantize_money(self.total_revenue - self.total_expense)

    @property
    def total_equity_with_reserve(self) -> Decimal:
        """Equity accounts plus the translation reserve."""
        return quantize_money(self.total_equity + self.translation_reserve)

    @property
    def balance_difference(self) -> Decimal:
        """Assets - liabilities - equity including the reserve.

        Zero for a balanced set of trial balances; a non-zero value means the
        source ledger or the reserve is inconsistent.
        """
        return quantize_money(
            self.total_assets
            - self.total_liabilities
            - self.total_equity_with_reserve
        )

    @property
    def equity_section(self) -> Dict[str, Decimal]:
        """Equity lines plus the reserve, ready for the balance sheet."""
        section = dict(self.equity)
        section[TRANSLATION_RESERVE_ACCOUNT] = quantize_money(
            section.get(TRANSLATION_RESERVE_ACCOUNT, ZERO) + self.translation_reserve
        )
        return section

    def member(self, target_entity_id: UUID) -> Optional[EntityTranslation]:
        """Return the translation of one member (``None`` when absent)."""
        for member in self.members:
            if member.entity_id == target_entity_id:
                return member
        return None


def _merge(bucket: Dict[str, Decimal], rows: Dict[str, Decimal]) -> None:
    """Add ``rows`` into ``bucket`` in place."""
    for code, amount in rows.items():
        bucket[code] = quantize_money(bucket.get(code, ZERO) + amount)


def aggregate_translations(
    group_id: UUID,
    reporting_currency: str,
    period: str,
    members: Sequence[EntityTranslation],
) -> GroupTranslation:
    """Aggregate translated member trial balances into one group report.

    Each member was already translated with its own closing/average/historical
    rates, so summing the translated numbers performs the aggregation and
    translation steps of ``24-ownership-consolidation.md`` together. Account
    codes are assumed to belong to one shared group chart; mapping a local chart
    onto the group chart belongs to the adjustment stage.

    The translation reserve is computed once from the aggregated totals, which
    makes :attr:`GroupTranslation.balance_difference` exactly zero by
    construction.
    """
    balance_sheet: Dict[str, Decimal] = {}
    income_statement: Dict[str, Decimal] = {}
    equity: Dict[str, Decimal] = {}

    total_assets = ZERO
    total_liabilities = ZERO
    total_equity = ZERO
    total_revenue = ZERO
    total_expense = ZERO

    for member in members:
        result = member.result
        _merge(balance_sheet, result.balance_sheet)
        _merge(income_statement, result.income_statement)
        _merge(equity, result.equity)
        total_assets += result.total_assets
        total_liabilities += result.total_liabilities
        total_equity += result.total_equity
        total_revenue += result.total_revenue
        total_expense += result.total_expense

    total_assets = quantize_money(total_assets)
    total_liabilities = quantize_money(total_liabilities)
    total_equity = quantize_money(total_equity)

    return GroupTranslation(
        group_id=group_id,
        reporting_currency=reporting_currency,
        period=period,
        members=tuple(members),
        balance_sheet=balance_sheet,
        income_statement=income_statement,
        equity=equity,
        total_assets=total_assets,
        total_liabilities=total_liabilities,
        total_equity=total_equity,
        total_revenue=quantize_money(total_revenue),
        total_expense=quantize_money(total_expense),
        translation_reserve=calculate_translation_reserve(
            total_assets, total_liabilities, total_equity
        ),
    )


def translate_group(
    session: Session, group_id: UUID, period: str
) -> GroupTranslation:
    """Translate every member of a reporting group for ``period``.

    The consolidation perimeter is ``group_memberships``: only entities whose
    membership overlaps the period are translated. Ownership weighting, NCI,
    goodwill, and intercompany elimination are *not* applied here; they are the
    adjustment stage of ``24-ownership-consolidation.md`` and are built on top
    of this result.

    Raises:
        ValueError: When the group is missing or inactive, has no member active
            in the period, or a member company/required rate is missing.
    """
    # scope-exempt: laporan konsolidasi lintas entitas; grup dan keanggotaannya
    # bersifat global (tanpa company_id/branch_id) dan akses dikontrol katalog
    # permission grup.
    group = session.scalars(
        select(ReportingGroup).where(
            ReportingGroup.id == group_id,
            ReportingGroup.is_active.is_(True),
        )
    ).first()
    if group is None:
        raise ValueError("Grup konsolidasi tidak ditemukan atau tidak aktif.")

    start, end = period_bounds(period)
    stmt = (
        select(GroupMembership.entity_id)
        .where(
            GroupMembership.group_id == group_id,
            GroupMembership.is_active.is_(True),
            GroupMembership.effective_from <= end,
            or_(
                GroupMembership.effective_to.is_(None),
                GroupMembership.effective_to >= start,
            ),
        )
        .distinct()
    )
    entity_ids = sorted(set(session.scalars(stmt).all()), key=str)
    if not entity_ids:
        raise ValueError(
            f"Grup '{group.code}' belum punya anggota aktif pada periode {period}."
        )

    companies = {
        company.id: company
        for company in session.scalars(
            select(Company).where(Company.id.in_(entity_ids))
        ).all()
    }
    missing = [
        str(entity_id) for entity_id in entity_ids if entity_id not in companies
    ]
    if missing:
        raise ValueError(
            "Entitas anggota grup tidak ditemukan: " + ", ".join(missing)
        )

    members: list[EntityTranslation] = []
    for entity_id in entity_ids:
        company = companies[entity_id]
        try:
            translated = _translate_loaded_entity(
                session, company, group, period
            )
        except ValueError as exc:
            # Name the entity: a missing rate is otherwise hard to trace back.
            raise ValueError(f"Entitas '{company.code}': {exc}") from exc
        members.append(
            EntityTranslation(
                entity_id=company.id,
                entity_code=company.code,
                entity_name=company.name,
                entity_currency=company.currency_code,
                result=translated,
            )
        )

    return aggregate_translations(
        group.id, group.reporting_currency, period, members
    )




def convert_amount_to_currency(
    session: Session,
    amount: Decimal,
    from_currency: str,
    to_currency: str,
    on_date: date,
    rate_type: "TranslationType | str" = TranslationType.CLOSING,
) -> Decimal:
    """Translate one amount between two currencies on a given date.

    A transaction is converted with the rate in force on its own date, hence the
    default ``CLOSING`` family: for a single day the closing rate is the spot
    rate.
    """
    rate = get_rate(session, from_currency, to_currency, on_date, rate_type)
    return convert_amount(amount, rate)


def convert_to_group_currency(
    session: Session,
    amount: Decimal,
    from_currency: str,
    group_id: UUID,
    on_date: date,
    rate_type: "TranslationType | str" = TranslationType.CLOSING,
) -> Decimal:
    """Translate ``amount`` into the reporting currency of ``group_id``.

    Raises:
        ValueError: When the group or the rate is missing.
    """
    # scope-exempt: grup konsolidasi bersifat global (tanpa company_id/branch_id);
    # akses dikontrol katalog permission group_intercompany.
    group = session.get(ReportingGroup, group_id)
    if group is None:
        raise ValueError("Grup konsolidasi tidak ditemukan.")
    return convert_amount_to_currency(
        session,
        amount,
        from_currency,
        group.reporting_currency,
        on_date,
        rate_type,
    )


@dataclass(frozen=True)
class ConvertedAmount:
    """A document total recorded in its own currency and in the entity's."""

    currency: str
    functional_currency: str
    exchange_rate: Decimal
    amount: Decimal
    amount_in_base_ccy: Decimal

    @property
    def is_identity(self) -> bool:
        """True when the transaction currency is the functional currency."""
        return self.currency == self.functional_currency


def functional_currency(
    session: Session, target_company_id: Optional[UUID]
) -> Optional[str]:
    """ISO-4217 functional currency of a company, or ``None`` when unknown.

    A missing company (no location selected, an unrestricted script scope, or a
    deleted company) returns ``None`` instead of raising, so a caller can fall
    back to the transaction currency rather than inventing one.
    """
    if target_company_id is None:
        return None
    company = session.scalars(
        select(Company).where(Company.id == target_company_id)
    ).first()
    if company is None:
        return None
    code = (company.currency_code or "").strip().upper()
    return code or None


def convert_document_total(
    session: Session,
    amount: Decimal,
    currency: str,
    target_company_id: Optional[UUID],
    on_date: date,
    rate_type: "TranslationType | str" = TranslationType.CLOSING,
) -> ConvertedAmount:
    """Record a transaction total in ``currency`` and the functional currency.

    ``21-multi-currency.md`` requires every transaction to store the amount in
    its own currency *and* converted to the entity's functional currency at the
    transaction date. The functional currency is the company's
    ``currency_code``; when no company is selected the transaction currency is
    used as the functional one, so the amount stays unchanged with rate ``1``
    instead of being guessed.

    Raises:
        ValueError: When the total is negative, the currency is invalid, or the
            rate for the pair and date is missing.
    """
    functional = functional_currency(session, target_company_id)
    code = (currency or "").strip().upper() or (functional or "")
    if len(code) != 3 or not code.isalpha():
        raise ValueError(
            "Mata uang transaksi harus 3 huruf sesuai ISO 4217 (mis. IDR)."
        )
    total = quantize_money(Decimal(amount))
    if total < ZERO:
        raise ValueError("Total dokumen tidak boleh negatif.")

    base_code = functional or code
    rate = get_rate(session, code, base_code, on_date, rate_type)
    return ConvertedAmount(
        currency=code,
        functional_currency=base_code,
        exchange_rate=quantize_rate(rate),
        amount=total,
        amount_in_base_ccy=convert_amount(total, rate),
    )



__all__ = [
    "AccountBalance",
    "ConvertedAmount",
    "DEBIT_NORMAL_TYPES",
    "EntityTranslation",
    "GroupTranslation",
    "MONEY_QUANTUM",
    "ONE",
    "RATE_BY_ACCOUNT_TYPE",
    "RATE_QUANTUM",
    "RateSet",
    "TRANSLATION_RESERVE_ACCOUNT",
    "TranslationResult",
    "ZERO",
    "aggregate_translations",
    "as_rate_type",
    "calculate_translation_reserve",
    "convert_amount",
    "convert_amount_to_currency",
    "convert_document_total",
    "convert_to_group_currency",
    "functional_currency",
    "get_rate",
    "get_rates",
    "load_account_balances",
    "period_bounds",
    "period_end",
    "quantize_money",
    "quantize_rate",
    "translate_account_balances",
    "translate_entity",
    "translate_group",
]



