---
disabled: true
---
# 01 — Project Goal: ERP Multi-Company, Multi-Branch, Multi-Group

## Visi

Membangun **Desktop ERP** untuk perusahaan menengah dengan struktur grup
(multi-company, multi-branch, multi-group) yang mendukung **konsolidasi
keuangan resmi sesuai PSAK 65 / IFRS 10**.

## Scope

### In Scope

1. **Multi-Company** — banyak entitas legal (PT, CV, Koperasi, Yayasan, Perum,
   PO, Firma, Lainnya) dengan NPWP dan laporan keuangan sendiri.
2. **Multi-Branch** — banyak unit operasional (cabang, gudang, pabrik, outlet)
   di bawah satu entitas legal.
3. **Multi-Group** — banyak grup konsolidasi (legal group dengan holding formal,
   managerial group tanpa entitas legal parent).
4. **Ownership** — kepemilikan saham berjenjang, parsial, dengan histori
   periode; direct vs effective ownership; control vs ownership.
5. **Intercompany** — transaksi antar entitas dengan penandaan, pasangan,
   rekonsiliasi, dan eliminasi otomatis.
6. **Konsolidasi PSAK 65** — agregasi, translasi, eliminasi, NCI, goodwill,
   penyajian laporan konsolidasi.
7. **Multi-Currency** — mata uang fungsional per entitas, mata uang pelaporan
   per grup, kurs closing/average/historical.
8. **Period Closing** — dua level: per entitas dan per grup, dengan status
   OPEN/CLOSED/LOCKED dan snapshot kepemilikan.
9. **Modul Operasional** — master data, inventory, purchasing, sales,
   accounting.
10. **Audit Trail** — semua perubahan tercatat (siapa, kapan, apa, nilai lama/baru).

### Out of Scope (untuk saat ini)

- Manufacturing (BOM, work order) — bisa ditambah nanti.
- HR & Payroll — bisa ditambah nanti.
- Project/Job costing — bisa ditambah nanti.
- Mobile app — desktop dulu.
- Multi-tenant SaaS — single-tenant desktop dulu.

## Target Akhir

ERP yang bisa:
- Menangani grup dengan **holding formal PT** maupun **grup manajerial** tanpa
  entitas legal parent.
- Menghitung **effective ownership** berjenjang (A → B → C) dengan deteksi
  siklus dan multiple path.
- Menghitung **NCI** (non-controlling interest) untuk kepemilikan < 100%.
- Menghitung **goodwill** dari akuisisi.
- Melakukan **eliminasi intercompany** otomatis (saldo, transaksi, dividen,
  investasi, laba belum terealisasi).
- Menghasilkan **laporan konsolidasi** (neraca, laba rugi, arus kas, perubahan
  ekuitas, catatan) sesuai PSAK 65.
- Melakukan **translasi multi-currency** dengan kurs berbeda per komponen.
- Melakukan **closing 2 level** dengan snapshot kepemilikan.

## Roadmap Ringkas

| Fase | Fokus | Estimasi |
| --- | --- | --- |
| A | Tools & konsistensi (rules, skill) | 3–5 hari |
| B | Skill tambahan | 2–3 hari |
| C | Stabilisasi P0 (bug integritas) | 1 minggu |
| D | Safety net (backup, rollback, feature flag, seeder) | 2–3 hari |
| E | Fondasi entitas (legal entity, group, ownership, context) | 1–2 minggu |
| F | Management view (dashboard gabungan, intercompany flag) | 1 minggu |
| G | Konsolidasi PSAK 65 (NCI, goodwill, eliminasi, translasi, closing) | 2–3 minggu |
| H | Hardening (audit, performance, dokumentasi) | 1 minggu |
| **Total** | | **~7–10 minggu** |

## Prinsip Desain

1. **Pisahkan konsep** — legal entity, operational unit, reporting group,
   shareholder adalah konsep berbeda.
2. **Holding bukan bentuk hukum** — holding adalah peran di lapisan
   kepemilikan/pelaporan.
3. **Kepemilikan punya periode** — jangan simpan hanya persentase terkini.
4. **Direct vs effective ownership** — bedakan sejak awal.
5. **Ownership vs control** — konsolidasi berdasarkan control (PSAK 65).
6. **Satu entitas banyak grup** — grup legal, manajerial, pajak.
7. **Intercompany berpasangan** — dan bisa direkonsiliasi.
8. **Closing 2 level** — per entitas dan per grup.
9. **Snapshot kepemilikan** — untuk audit periode lampau.
10. **NCI wajib** — jika kepemilikan < 100%.
11. **Goodwill hanya di konsolidasi** — bukan di entitas legal.
12. **Multi-currency** — bedakan mata uang fungsional vs pelaporan.

## Referensi

- PSAK 65 — Laporan Keuangan Konsolidasian.
- IFRS 10 — Consolidated Financial Statements.
- `15-model-layout.md` — layout model.
- `16-model-group-consolidation.md` — model ownership, group, intercompany.
- `24-ownership-consolidation.md` — logika konsolidasi.