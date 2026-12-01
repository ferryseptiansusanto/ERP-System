---
disabled: true
---
# 21 — Multi-Currency & Translation

## Tujuan

ERP multi-company dengan entitas di berbagai mata uang membutuhkan:
- Mata uang fungsional per entitas.
- Mata uang pelaporan per grup.
- Kurs berbeda untuk neraca / laba rugi / ekuitas.
- Translasi saat konsolidasi.

## Konsep

### Mata Uang Fungsional vs Pelaporan

| Konsep | Dimana | Contoh |
| --- | --- | --- |
| **Fungsional** | `companies.base_currency` | PT Alpha (IDR), PT Beta (USD) |
| **Pelaporan** | `reporting_groups.reporting_currency` | Grup Sejahtera (IDR) |
| **Transaksi** | `transaction.currency` | Invoice dalam USD |

### Jenis Kurs

| Tipe | Kode | Dipakai untuk |
| --- | --- | --- |
| **Closing** | `CLOSING` | Neraca (aset, liabilitas) |
| **Average** | `AVERAGE` | Laba rugi (pendapatan, beban) |
| **Historical** | `HISTORICAL` | Ekuitas (modal, laba ditahan) |

### Model `ExchangeRate`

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

**Constraint:** `UNIQUE (from_currency, to_currency, rate_date, rate_type)`.

## Aturan Translasi

### 1. Neraca → Kurs Closing

    def translate_balance_sheet(
        session: Session,
        entity_id: UUID,
        group_id: UUID,
        period: str,
    ) -> dict[str, Decimal]:
        """Translate balance sheet accounts using closing rate."""
        entity = session.get(Company, entity_id)
        group = session.get(ReportingGroup, group_id)
        if entity.base_currency == group.reporting_currency:
            return _get_balances(session, entity_id, period)
        rate = _get_rate(
            session,
            from_ccy=entity.base_currency,
            to_ccy=group.reporting_currency,
            rate_date=_period_end(period),
            rate_type=TranslationType.CLOSING,
        )
        balances = _get_balances(session, entity_id, period)
        return {acc: bal * rate for acc, bal in balances.items()}

### 2. Laba Rugi → Kurs Average

    def translate_income_statement(
        session: Session,
        entity_id: UUID,
        group_id: UUID,
        period: str,
    ) -> dict[str, Decimal]:
        """Translate income statement accounts using average rate."""
        ...
        rate = _get_rate(..., rate_type=TranslationType.AVERAGE)
        ...

### 3. Ekuitas → Kurs Historical

    def translate_equity(
        session: Session,
        entity_id: UUID,
        group_id: UUID,
        period: str,
    ) -> dict[str, Decimal]:
        """Translate equity accounts using historical rate."""
        ...
        rate = _get_rate(..., rate_type=TranslationType.HISTORICAL)
        ...

### 4. Selisih Translasi → Ekuitas Terpisah

Selisih antara:
- Total aset - total liabilitas (setelah translasi closing) - ekuitas (setelah translasi historical)

→ masuk ke **komponen ekuitas terpisah** (`translation_reserve`), **bukan** laba rugi.

    def calculate_translation_reserve(
        translated_assets: Decimal,
        translated_liabilities: Decimal,
        translated_equity: Decimal,
    ) -> Decimal:
        """Translation difference goes to equity, not P&L."""
        return translated_assets - translated_liabilities - translated_equity

## Aturan

1. **Setiap entitas** punya `base_currency` (ISO 4217).
2. **Setiap grup** punya `reporting_currency` (ISO 4217).
3. **Transaksi** dicatat dalam `currency` (mata uang transaksi) + `amount` +
   `amount_in_base_ccy` (dikonversi ke base currency entitas saat transaksi).
4. **Saat konsolidasi**, saldo ditranslasi ke `reporting_currency` grup.
5. **Kurs berbeda** per komponen: neraca (closing), laba rugi (average),
   ekuitas (historical).
6. **Selisih translasi** → ekuitas terpisah, bukan laba rugi.
7. **Kurs wajib punya tanggal** — jangan simpan kurs tanpa `rate_date`.
8. **`float` dilarang** — pakai `Decimal` dan `Numeric(18, 6)`.

## Testing

Test wajib mencakup:
- Entitas dengan base currency = reporting currency → no translation.
- Entitas dengan base currency berbeda → translasi dengan kurs benar.
- Neraca pakai closing rate.
- Laba rugi pakai average rate.
- Ekuitas pakai historical rate.
- Selisih translasi masuk ekuitas, bukan laba rugi.
- Kurs tidak ada untuk tanggal tertentu → error yang jelas.
- `UNIQUE` constraint di `exchange_rates`.

## Referensi

- `16-model-group-consolidation.md` — model `ExchangeRate`.
- `20-database.md` — numeric precision.
- `24-ownership-consolidation.md` — konsolidasi.
- PSAK 65 — translasi mata uang asing.