---
disabled: true
---
# 24 — Ownership & Consolidation

## Tujuan

Membangun mesin konsolidasi yang benar sesuai PSAK 65 / IFRS 10:
- Hitung effective ownership berjenjang.
- Deteksi siklus (cross-holding).
- Multiple path aggregation.
- NCI (non-controlling interest).
- Goodwill.

## Konsep

### Direct vs Effective Ownership

| Jenis | Definisi | Contoh |
| --- | --- | --- |
| **Direct** | Persentase saham langsung | PT A punya 60% PT B |
| **Effective** | Persentase setelah dikalikan berjenjang | PT A → 60% PT B → 100% PT C = effective C = 60% |

### Control vs Ownership

- **Ownership** = persentase saham.
- **Control** = kemampuan mengendalikan (bisa ≥ 50%, bisa < 50% jika ada
  perjanjian khusus).
- **Konsolidasi** berdasarkan `has_control = True` (PSAK 65), bukan hanya
  `effective_pct >= 50`.

### NCI (Non-Controlling Interest)

- Jika kepemilikan < 100%, ada porsi pemilik lain.
- Laba bersih & ekuitas dipisah: bagian induk vs bagian NCI.
- NCI dihitung dari `effective_pct < 100`.

### Goodwill

- Selisih antara harga akuisisi dan nilai wajar aset neto.
- Muncul **hanya di level konsolidasi**, bukan di entitas legal.
- `goodwill = purchase_price - (net_assets_fair_value × ownership_pct)`.
- Perlu amortisasi/impairment periodik.

## Algoritma

### 1. Recursive Traversal (Effective Ownership)

    def calculate_effective_ownership(
        session: Session,
        group_id: UUID,
        entity_id: UUID,
        as_of_date: date,
    ) -> Decimal:
        """Calculate effective ownership recursively."""
        # 1. Ambil semua group_memberships untuk grup ini
        # 2. Bangun graf (parent -> child)
        # 3. Traverse dari root ke entity_id
        # 4. Kalikan ownership_pct di setiap edge
        # 5. Jumlahkan semua path (multiple path)
        ...

### 2. Deteksi Siklus (Cross-Holding)

    def detect_cycles(
        session: Session,
        group_id: UUID,
    ) -> list[list[UUID]]:
        """Detect cross-holding cycles in ownership graph."""
        # 1. Bangun graf
        # 2. DFS dengan visited set
        # 3. Jika ada edge yang kembali ke node yang sedang dikunjungi -> siklus
        # 4. Return list of cycles
        ...

### 3. Multiple Path Aggregation

Jika entity C dimiliki via:
- Path 1: A → C (30%)
- Path 2: A → B → C (40% × 100% = 40%)
- Total effective: 30% + 40% = 70%

    def aggregate_multiple_paths(
        paths: list[list[Decimal]],
    ) -> Decimal:
        """Sum effective ownership across all paths."""
        return sum(_multiply_path(path) for path in paths)

### 4. NCI Calculation

    def calculate_nci(
        session: Session,
        group_id: UUID,
        entity_id: UUID,
        period: str,
    ) -> NciCalculation:
        """Calculate NCI for an entity in a period."""
        effective_pct = calculate_effective_ownership(...)
        nci_pct = Decimal("100") - effective_pct
        # Ambil laba bersih & ekuitas entitas
        net_profit = _get_net_profit(session, entity_id, period)
        equity = _get_equity(session, entity_id, period)
        return NciCalculation(
            group_id=group_id,
            entity_id=entity_id,
            period=period,
            nci_pct=nci_pct,
            nci_profit_share=net_profit * nci_pct / Decimal("100"),
            nci_equity_share=equity * nci_pct / Decimal("100"),
        )

### 5. Goodwill Calculation

    def calculate_goodwill(
        session: Session,
        acquisition_id: UUID,
    ) -> Goodwill:
        """Calculate goodwill from an acquisition."""
        acq = session.get(Acquisition, acquisition_id)
        goodwill_amount = acq.purchase_price - (
            acq.net_assets_fair_value * acq.ownership_pct / Decimal("100")
        )
        return Goodwill(
            acquisition_id=acquisition_id,
            group_id=acq.group_id,
            initial_amount=goodwill_amount,
            accumulated_impairment=Decimal("0"),
        )

## Konsolidasi (Tahapan)

1. **Agregasi** — jumlahkan saldo semua entitas anggota.
2. **Translasi** — konversi ke mata uang pelaporan grup (lihat `21-multi-currency.md`).
3. **Eliminasi** — hapus transaksi intercompany (lihat `22-intercompany.md`).
4. **Penyesuaian** — akuntansi akuisisi, goodwill, NCI.
5. **Penyajian** — laporan konsolidasi final.

## Aturan

1. **Konsolidasi** berdasarkan `has_control = True` (PSAK 65).
2. **NCI** dihitung jika `effective_pct < 100`.
3. **Goodwill** hanya di level konsolidasi.
4. **Deteksi siklus** wajib — cegah infinite loop.
5. **Multiple path** dijumlahkan.
6. **Snapshot** wajib disimpan saat closing grup.
7. **Selisih translasi** → ekuitas terpisah (lihat `21-multi-currency.md`).

## Testing

Test wajib mencakup:
- Effective ownership: A→B 60%, B→C 100% → C = 60%.
- Multiple path: A→C 30% + A→B→C 40% → total 70%.
- Deteksi siklus: A→B→A → error.
- NCI: 80% → NCI 20%.
- Goodwill: purchase_price 1000, net_assets 800, 80% → goodwill 360.
- Eliminasi intercompany (lihat `22-intercompany.md`).
- Translasi (lihat `21-multi-currency.md`).

## Referensi

- `16-model-group-consolidation.md` — model ownership.
- `21-multi-currency.md` — translasi.
- `22-intercompany.md` — intercompany.
- `23-period-closing.md` — closing.
- PSAK 65 — Laporan Keuangan Konsolidasian.
- IFRS 10 — Consolidated Financial Statements.