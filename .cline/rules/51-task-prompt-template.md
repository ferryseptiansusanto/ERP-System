---
disabled: true
---
# 51 — Task Prompt Template

Copy template ini setiap kali memulai task baru di Cline.

---

## PROMPT

Kerjakan Task [TASK-ID] — [JUDUL TASK].

### Konteks
- Fase: [Fase X]
- Epic: [Epic X.Y]
- Dependency: [task yang harus sudah DONE]

### Deskripsi
[deskripsi task dari roadmap]

### File yang Relevan
- [file1]
- [file2]
- [file3]

### DoD (Definition of Done)
- [ ] DoD 1
- [ ] DoD 2
- [ ] DoD 3
- [ ] Test pass
- [ ] Tidak ada regresi

### Aturan
- Ikuti `50-cline-execution.md`.
- Satu task saja. Jangan lompat.
- Tulis test bersamaan.
- Jangan ubah file di luar scope.
- Jika butuh keputusan, BERHENTI dan tanya.

### Output yang Diharapkan
Laporan sesuai format `50-cline-execution.md`.

MULAI.

---

## Contoh Terisi

Kerjakan Task T0.1.2 — Enforce company_id/branch_id non-nullable di StockMove.

### Konteks
- Fase: 0
- Epic: 0.1 (Integritas Stock Move)
- Dependency: T0.1.1 (audit pembuatan stock move) — DONE

### Deskripsi
Wajibkan company_id dan branch_id di model StockMove menjadi non-nullable.
Tambahkan constraint di database. Update semua factory/seeder.

### File yang Relevan
- model/inventory.py
- alembic/versions/ (buat migrasi baru)
- tests/factories/stock_move_factory.py
- tests/unit/test_stock_move.py

### DoD
- [ ] Migrasi baru: company_id, branch_id NOT NULL
- [ ] Model: Mapped[UUID] (bukan Optional)
- [ ] Factory: selalu isi company_id, branch_id
- [ ] Test: create tanpa company_id → error
- [ ] Test: create dengan company_id → sukses
- [ ] Test pass semua
- [ ] Tidak ada regresi di test lain

### Aturan
- Ikuti `50-cline-execution.md`.
- Satu task saja.
- Tulis test bersamaan.
- Jangan ubah file di luar scope.
- Jika butuh keputusan, BERHENTI dan tanya.

### Output
Laporan sesuai format `50-cline-execution.md`.

MULAI.