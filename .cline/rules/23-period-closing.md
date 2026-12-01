---
disabled: true
---
# 23 — Period Closing (2 Level)

## Tujuan

Menutup buku (closing) di dua level berbeda:
- **Per entitas** — entitas legal menutup bukunya sendiri.
- **Per grup** — grup menutup konsolidasi setelah semua entitas tutup.

## Konsep

### Dua Level Closing

| Level | Scope | Kapan | Efek |
| --- | --- | --- | --- |
| **Entity** | Satu entitas legal | Akhir periode | Blokir posting biasa di entitas |
| **Group** | Satu grup konsolidasi | Setelah semua entitas tutup | Snapshot konsolidasi, blokir perubahan |

### Status Closing

| Status | Keterangan |
| --- | --- |
| `OPEN` | Masih bisa posting biasa |
| `CLOSED` | Tidak bisa posting biasa, hanya jurnal penyesuaian |
| `LOCKED` | Tidak bisa diubah sama sekali (audit) |

### Model `PeriodClosing`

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

**Constraint:** `UNIQUE (scope_type, scope_id, period)`.

## Alur Closing

### 1. Closing per Entitas

    def close_entity_period(
        session: Session,
        entity_id: UUID,
        period: str,
        user_id: UUID,
    ) -> None:
        """Close a period for a single entity."""
        # 1. Validasi tidak ada transaksi OPEN
        # 2. Validasi tidak ada dokumen DRAFT
        # 3. Buat record PeriodClosing (scope_type=ENTITY, status=CLOSED)
        # 4. Catat audit log

### 2. Closing per Grup

    def close_group_period(
        session: Session,
        group_id: UUID,
        period: str,
        user_id: UUID,
    ) -> None:
        """Close a period for a group (requires all member entities closed)."""
        # 1. Ambil semua entitas anggota grup
        # 2. Cek semua entitas sudah CLOSED untuk periode ini
        #    Jika ada yang belum -> ValueError
        # 3. Jalankan konsolidasi (agregasi, translasi, eliminasi)
        # 4. Simpan snapshot (ConsolidationSnapshot)
        # 5. Buat record PeriodClosing (scope_type=GROUP, status=CLOSED)
        # 6. Catat audit log

### 3. Snapshot saat Closing Grup

    def save_consolidation_snapshot(
        session: Session,
        group_id: UUID,
        period: str,
    ) -> None:
        """Save ownership + balances snapshot at group closing."""
        members = _get_group_members(session, group_id, period)
        for member in members:
            # Hitung effective_pct
            effective_pct = _calculate_effective_ownership(member)
            # Translasi saldo ke mata uang grup
            balances = _translate_balances(session, member.entity_id, period)
            # Simpan snapshot
            session.add(ConsolidationSnapshot(
                group_id=group_id,
                period=period,
                entity_id=member.entity_id,
                effective_pct=effective_pct,
                balances=balances,
            ))

## Aturan

1. **Closing per entitas** bisa beda waktu antar entitas.
2. **Closing per grup** hanya bisa jika **semua** entitas anggota sudah CLOSED.
3. **Status LOCKED** tidak bisa diubah sama sekali.
4. **Snapshot** wajib disimpan saat closing grup.
5. **Perubahan kepemilikan setelah closing** → picu restatement/adjustment
   periode berikutnya.
6. **Audit log** wajib untuk setiap closing (siapa, kapan, periode apa).

## Restatement

Jika setelah closing ada perubahan (misal: koreksi transaksi, perubahan
kepemilikan):

1. **Jangan buka kembali periode yang sudah CLOSED/LOCKED.**
2. Buat **jurnal penyesuaian** di periode berikutnya.
3. Catat sebagai **restatement** (jika material).
4. Update snapshot jika perlu (dengan audit trail).

## Testing

Test wajib mencakup:
- Closing entitas → status CLOSED.
- Posting setelah CLOSED → ditolak.
- Closing grup tanpa semua entitas CLOSED → ValueError.
- Closing grup → snapshot tersimpan.
- Status LOCKED → tidak bisa diubah.
- Restatement setelah closing → jurnal penyesuaian di periode berikutnya.
- Audit log untuk setiap closing.

## Referensi

- `16-model-group-consolidation.md` — model `PeriodClosing`, `ConsolidationSnapshot`.
- `24-ownership-consolidation.md` — konsolidasi.
- PSAK 65 — periode pelaporan.