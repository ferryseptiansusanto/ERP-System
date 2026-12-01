---
disabled: true
---
# 16 — Model: Group, Ownership, Intercompany, Consolidation

File ini mendefinisikan **model ideal** untuk entitas grup, kepemilikan,
intercompany, dan konsolidasi. Semua model di file ini ada di domain file
masing-masing (lihat `15-model-layout.md`).

## Prinsip

1. **Pisahkan konsep** — legal entity, operational unit, reporting group,
   shareholder adalah konsep berbeda.
2. **Holding bukan bentuk hukum** — holding adalah peran.
3. **Kepemilikan punya periode** — `effective_from` / `effective_to`.
4. **Direct vs effective ownership** — bedakan.
5. **Ownership vs control** — bedakan.
6. **Satu entitas banyak grup** — `group_memberships`.
7. **Intercompany berpasangan** — dan bisa direkonsiliasi.
8. **Closing 2 level** — per entitas dan per grup.
9. **Snapshot kepemilikan** — untuk audit.
10. **NCI wajib** — jika kepemilikan < 100%.
11. **Goodwill hanya di konsolidasi** — bukan di entitas legal.
12. **Multi-currency** — bedakan mata uang fungsional vs pelaporan.

## Model: Group (`model/group.py`)

### `ReportingGroup`

    class ReportingGroup(AuditMixin, Base):
        """A consolidation group (legal or managerial)."""

        __tablename__ = "reporting_groups"

        id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
        code: Mapped[str] = mapped_column(String(20), unique=True, nullable=False)
        name: Mapped[str] = mapped_column(String(200), nullable=False)
        group_type: Mapped[GroupType] = mapped_column(
            Enum(GroupType), nullable=False
        )  # LEGAL / MANAGERIAL
        parent_entity_id: Mapped[UUID | None] = mapped_column(
            ForeignKey("companies.id"), nullable=True
        )  # NULL untuk managerial group
        reporting_currency: Mapped[str] = mapped_column(String(3), nullable=False)
        consolidation_policy: Mapped[dict | None] = mapped_column(JSON, nullable=True)
        is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

**Aturan:**
- `group_type = LEGAL` → `parent_entity_id` **wajib** ada (holding formal).
- `group_type = MANAGERIAL` → `parent_entity_id` **wajib** NULL.
- Constraint: `CheckConstraint` untuk aturan di atas.

### `Shareholder`

    class Shareholder(AuditMixin, Base):
        """A shareholder (individual, entity, foundation, government)."""

        __tablename__ = "shareholders"

        id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
        shareholder_type: Mapped[str] = mapped_column(String(30), nullable=False)
        # INDIVIDUAL / ENTITY / FOUNDATION / GOVERNMENT / OTHER
        name: Mapped[str] = mapped_column(String(200), nullable=False)
        identity_number: Mapped[str | None] = mapped_column(String(50), nullable=True)
        # NPWP / KTP / passport
        entity_id: Mapped[UUID | None] = mapped_column(
            ForeignKey("companies.id"), nullable=True
        )  # Jika shareholder adalah entitas legal

### `Ownership`

    class Ownership(AuditMixin, Base):
        """Share ownership of a shareholder in an entity, with period."""

        __tablename__ = "ownerships"

        id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
        shareholder_id: Mapped[UUID] = mapped_column(
            ForeignKey("shareholders.id"), nullable=False
        )
        entity_id: Mapped[UUID] = mapped_column(
            ForeignKey("companies.id"), nullable=False
        )
        direct_pct: Mapped[Decimal] = mapped_column(Numeric(6, 3), nullable=False)
        effective_pct: Mapped[Decimal] = mapped_column(Numeric(6, 3), nullable=False)
        control_pct: Mapped[Decimal] = mapped_column(Numeric(6, 3), nullable=False)
        has_control: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
        effective_from: Mapped[date] = mapped_column(Date, nullable=False)
        effective_to: Mapped[date | None] = mapped_column(Date, nullable=True)

**Aturan:**
- `direct_pct` = persentase saham langsung.
- `effective_pct` = persentase efektif (dihitung berjenjang).
- `control_pct` = persentase kontrol (bisa beda dari ownership).
- `has_control` = True jika shareholder mengendalikan entitas (PSAK 65).
- `effective_from` / `effective_to` = periode kepemilikan.
- Constraint: `direct_pct`, `effective_pct`, `control_pct` ∈ (0, 100].

### `GroupMembership`

    class GroupMembership(AuditMixin, Base):
        """Membership of an entity in a reporting group, with period."""

        __tablename__ = "group_memberships"

        id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
        group_id: Mapped[UUID] = mapped_column(
            ForeignKey("reporting_groups.id"), nullable=False
        )
        entity_id: Mapped[UUID] = mapped_column(
            ForeignKey("companies.id"), nullable=False
        )
        parent_entity_id: Mapped[UUID | None] = mapped_column(
            ForeignKey("companies.id"), nullable=True
        )  # Untuk struktur berjenjang
        ownership_pct: Mapped[Decimal] = mapped_column(Numeric(6, 3), nullable=False)
        effective_from: Mapped[date] = mapped_column(Date, nullable=False)
        effective_to: Mapped[date | None] = mapped_column(Date, nullable=True)

**Aturan:**
- `parent_entity_id` = entitas yang memiliki entitas ini di dalam grup
  (untuk struktur berjenjang A → B → C).
- `ownership_pct` = persentase kepemilikan dalam grup.
- Constraint: `UNIQUE (group_id, entity_id, effective_from)`.

## Model: Intercompany (`model/intercompany.py`)

### `IntercompanyAccount`

    class IntercompanyAccount(AuditMixin, Base):
        """Mapping of intercompany accounts between two entities."""

        __tablename__ = "intercompany_accounts"

        id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
        group_id: Mapped[UUID] = mapped_column(
            ForeignKey("reporting_groups.id"), nullable=False
        )
        from_entity_id: Mapped[UUID] = mapped_column(
            ForeignKey("companies.id"), nullable=False
        )
        to_entity_id: Mapped[UUID] = mapped_column(
            ForeignKey("companies.id"), nullable=False
        )
        from_account_id: Mapped[UUID] = mapped_column(
            ForeignKey("chart_of_accounts.id"), nullable=False
        )
        to_account_id: Mapped[UUID] = mapped_column(
            ForeignKey("chart_of_accounts.id"), nullable=False
        )

**Aturan:**
- Mapping akun piutang/hutang antar entitas — untuk eliminasi.
- Constraint: `UNIQUE (group_id, from_entity_id, to_entity_id, from_account_id)`.

### `IntercompanyTransaction`

    class IntercompanyTransaction(AuditMixin, Base):
        """A transaction between two entities in the same group."""

        __tablename__ = "intercompany_transactions"

        id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
        group_id: Mapped[UUID] = mapped_column(
            ForeignKey("reporting_groups.id"), nullable=False
        )
        from_entity_id: Mapped[UUID] = mapped_column(
            ForeignKey("companies.id"), nullable=False
        )
        to_entity_id: Mapped[UUID] = mapped_column(
            ForeignKey("companies.id"), nullable=False
        )
        transaction_date: Mapped[date] = mapped_column(Date, nullable=False)
        doc_type: Mapped[str] = mapped_column(String(30), nullable=False)
        # INVOICE / PO / JOURNAL / LOAN / DIVIDEND
        doc_number: Mapped[str] = mapped_column(String(50), nullable=False)
        amount: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
        currency: Mapped[str] = mapped_column(String(3), nullable=False)
        amount_in_group_ccy: Mapped[Decimal] = mapped_column(
            Numeric(18, 4), nullable=False
        )
        is_eliminated: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
        eliminated_at: Mapped[datetime | None] = mapped_column(
            DateTime(timezone=True), nullable=True
        )

**Aturan:**
- `amount_in_group_ccy` = dikonversi ke `reporting_currency` grup.
- `is_eliminated` = flag eliminasi.
- Constraint: `from_entity_id <> to_entity_id`.

## Model: Consolidation (`model/consolidation.py`)

### `PeriodClosing`

    class PeriodClosing(AuditMixin, Base):
        """Period closing status per entity or per group."""

        __tablename__ = "period_closings"

        id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
        scope_type: Mapped[str] = mapped_column(String(10), nullable=False)
        # ENTITY / GROUP
        scope_id: Mapped[UUID] = mapped_column(nullable=False)
        # entity_id atau group_id
        period: Mapped[str] = mapped_column(String(7), nullable=False)  # YYYY-MM
        status: Mapped[ClosingStatus] = mapped_column(
            Enum(ClosingStatus), nullable=False
        )  # OPEN / CLOSED / LOCKED
        closed_by: Mapped[UUID | None] = mapped_column(
            ForeignKey("users.id"), nullable=True
        )
        closed_at: Mapped[datetime | None] = mapped_column(
            DateTime(timezone=True), nullable=True
        )
        notes: Mapped[str | None] = mapped_column(Text, nullable=True)

**Aturan:**
- `scope_type = ENTITY` → `scope_id` = entity_id.
- `scope_type = GROUP` → `scope_id` = group_id.
- Constraint: `UNIQUE (scope_type, scope_id, period)`.

### `ConsolidationSnapshot`

    class ConsolidationSnapshot(AuditMixin, Base):
        """Snapshot of ownership + balances at group closing time."""

        __tablename__ = "consolidation_snapshots"

        id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
        group_id: Mapped[UUID] = mapped_column(
            ForeignKey("reporting_groups.id"), nullable=False
        )
        period: Mapped[str] = mapped_column(String(7), nullable=False)
        entity_id: Mapped[UUID] = mapped_column(
            ForeignKey("companies.id"), nullable=False
        )
        effective_pct: Mapped[Decimal] = mapped_column(Numeric(6, 3), nullable=False)
        balances: Mapped[dict] = mapped_column(JSON, nullable=False)
        # {account_code: balance_in_group_ccy}

**Aturan:**
- Snapshot disimpan saat closing grup.
- `balances` = saldo per akun dalam mata uang grup.
- Untuk audit periode lampau.

### `ExchangeRate`

    class ExchangeRate(AuditMixin, Base):
        """Exchange rate for multi-currency translation."""

        __tablename__ = "exchange_rates"

        id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
        from_currency: Mapped[str] = mapped_column(String(3), nullable=False)
        to_currency: Mapped[str] = mapped_column(String(3), nullable=False)
        rate: Mapped[Decimal] = mapped_column(Numeric(18, 6), nullable=False)
        rate_date: Mapped[date] = mapped_column(Date, nullable=False)
        rate_type: Mapped[TranslationType] = mapped_column(
            Enum(TranslationType), nullable=False
        )  # CLOSING / AVERAGE / HISTORICAL

**Aturan:**
- `rate_type = CLOSING` → untuk neraca.
- `rate_type = AVERAGE` → untuk laba rugi.
- `rate_type = HISTORICAL` → untuk ekuitas.
- Constraint: `UNIQUE (from_currency, to_currency, rate_date, rate_type)`.

### `Acquisition`

    class Acquisition(AuditMixin, Base):
        """Acquisition history for goodwill calculation."""

        __tablename__ = "acquisitions"

        id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
        acquirer_entity_id: Mapped[UUID] = mapped_column(
            ForeignKey("companies.id"), nullable=False
        )
        acquired_entity_id: Mapped[UUID] = mapped_column(
            ForeignKey("companies.id"), nullable=False
        )
        acquisition_date: Mapped[date] = mapped_column(Date, nullable=False)
        purchase_price: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
        net_assets_fair_value: Mapped[Decimal] = mapped_column(
            Numeric(18, 4), nullable=False
        )
        ownership_pct: Mapped[Decimal] = mapped_column(Numeric(6, 3), nullable=False)

### `Goodwill`

    class Goodwill(AuditMixin, Base):
        """Goodwill from acquisition (only at consolidation level)."""

        __tablename__ = "goodwills"

        id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
        acquisition_id: Mapped[UUID] = mapped_column(
            ForeignKey("acquisitions.id"), nullable=False
        )
        group_id: Mapped[UUID] = mapped_column(
            ForeignKey("reporting_groups.id"), nullable=False
        )
        initial_amount: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
        accumulated_impairment: Mapped[Decimal] = mapped_column(
            Numeric(18, 4), default=Decimal("0.0000"), nullable=False
        )

### `NciCalculation`

    class NciCalculation(AuditMixin, Base):
        """NCI calculation per entity per period."""

        __tablename__ = "nci_calculations"

        id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
        group_id: Mapped[UUID] = mapped_column(
            ForeignKey("reporting_groups.id"), nullable=False
        )
        entity_id: Mapped[UUID] = mapped_column(
            ForeignKey("companies.id"), nullable=False
        )
        period: Mapped[str] = mapped_column(String(7), nullable=False)
        nci_pct: Mapped[Decimal] = mapped_column(Numeric(6, 3), nullable=False)
        nci_profit_share: Mapped[Decimal] = mapped_column(
            Numeric(18, 4), nullable=False
        )
        nci_equity_share: Mapped[Decimal] = mapped_column(
            Numeric(18, 4), nullable=False
        )

## Model: Context (`model/context.py`)

### `UserContextPreference`

    class UserContextPreference(AuditMixin, Base):
        """Persisted context preference per user."""

        __tablename__ = "user_context_preferences"

        id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
        user_id: Mapped[UUID] = mapped_column(
            ForeignKey("users.id"), unique=True, nullable=False
        )
        last_entity_id: Mapped[UUID | None] = mapped_column(
            ForeignKey("companies.id"), nullable=True
        )
        last_branch_id: Mapped[UUID | None] = mapped_column(
            ForeignKey("branches.id"), nullable=True
        )
        last_group_id: Mapped[UUID | None] = mapped_column(
            ForeignKey("reporting_groups.id"), nullable=True
        )

## Enum (di `model/base.py`)

    class LegalForm(str, Enum):
        PT = "PT"
        CV = "CV"
        KOPERASI = "KOPERASI"
        YAYASAN = "YAYASAN"
        PERUM = "PERUM"
        PO = "PO"
        FIRMA = "FIRMA"
        LAINNYA = "LAINNYA"


    class GroupType(str, Enum):
        LEGAL = "LEGAL"
        MANAGERIAL = "MANAGERIAL"


    class ClosingStatus(str, Enum):
        OPEN = "OPEN"
        CLOSED = "CLOSED"
        LOCKED = "LOCKED"


    class TranslationType(str, Enum):
        CLOSING = "CLOSING"
        AVERAGE = "AVERAGE"
        HISTORICAL = "HISTORICAL"

## Migrasi

Setiap model baru **wajib** punya Alembic migration:
- `upgrade()` — create table + constraint + index.
- `downgrade()` — drop table.
- Review manual untuk `ondelete`, `server_default`, partial index.

## Testing

Test wajib mencakup:
- Constraint `group_type` (LEGAL wajib parent, MANAGERIAL parent NULL).
- Constraint `UNIQUE` di `group_memberships`, `period_closings`, `exchange_rates`.
- Recursive ownership traversal.
- Deteksi siklus cross-holding.
- Multiple path aggregation.
- NCI calculation.
- Goodwill calculation.

## Referensi

- `15-model-layout.md` — layout model per domain.
- `20-database.md` — SQLAlchemy conventions.
- `24-ownership-consolidation.md` — logika konsolidasi.
- `21-multi-currency.md` — translasi kurs.
- `22-intercompany.md` — intercompany & eliminasi.
- `23-period-closing.md` — closing 2 level.