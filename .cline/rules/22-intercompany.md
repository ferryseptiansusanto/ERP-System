---
disabled: true
---
# 22 — Intercompany Transactions & Elimination

## Tujuan

Mencegah double counting dalam laporan konsolidasi dan memastikan transaksi
antar entitas dapat direkonsiliasi dan dieliminasi.

## Konsep

### Definisi Intercompany

Transaksi antar entitas **dalam satu grup** yang sama. Wajib ditandai
`is_intercompany = True` dan punya pasangan (`from_entity_id`, `to_entity_id`).

### Contoh

- PT A menjual barang ke PT B (satu grup).
- PT B membayar dividen ke PT A.
- PT A memberi pinjaman ke PT B.

## Model Data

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

## Jenis Eliminasi

1. **Eliminasi Saldo** — piutang vs hutang antar entitas.
2. **Eliminasi Transaksi** — penjualan vs pembelian antar entitas.
3. **Eliminasi Dividen** — dividen dari anak ke induk.
4. **Eliminasi Investasi** — investasi induk vs ekuitas anak.
5. **Eliminasi Laba Belum Terealisasi** — laba dari penjualan antar entitas
   yang barangnya masih di stok.

## Rekonsiliasi

Sebelum konsolidasi, transaksi intercompany **wajib** direkonsiliasi:

- Saldo piutang PT A ke PT B = Saldo hutang PT B ke PT A.
- Saldo penjualan PT A ke PT B = Saldo pembelian PT B dari PT A.

Jika ada **selisih**:
- Blokir konsolidasi.
- User harus menyesuaikan manual (dengan audit trail).
- Atau perbaiki data sumber.

## Aturan

1. **Setiap transaksi antar entitas** wajib ditandai `is_intercompany = True`.
2. **Wajib punya pasangan** (`from_entity_id`, `to_entity_id`).
3. **Wajib direkonsiliasi** sebelum konsolidasi.
4. **Eliminasi otomatis** saat konsolidasi (jika rekonsiliasi cocok).
5. **Audit trail** untuk setiap penyesuaian manual.
6. **Tidak boleh** ada transaksi intercompany lintas grup (beda grup = transaksi
   eksternal biasa).

## Testing

Test wajib mencakup:
- Deteksi transaksi intercompany (beda company dalam grup yang sama).
- Penandaan pasangan (from_entity, to_entity).
- Rekonsiliasi cocok → eliminasi otomatis.
- Rekonsiliasi selisih → blokir konsolidasi.
- Eliminasi saldo, transaksi, dividen, investasi.
- Eliminasi laba belum terealisasi.

## Referensi

- `16-model-group-consolidation.md` — model `IntercompanyTransaction`.
- `24-ownership-consolidation.md` — konsolidasi.
- PSAK 65 — eliminasi transaksi antar entitas.