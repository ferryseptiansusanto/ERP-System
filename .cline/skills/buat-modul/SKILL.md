---
name: buat-modul
description: Rancang dan implementasikan modul fitur baru ERP dengan Coordinator Pattern, UDF, SQLAlchemy, dan Flet. Gunakan saat membuat screen master data, dokumen, atau laporan.
---

# Membuat modul fitur

Gunakan skill ini untuk membuat modul fitur baru. Ikuti aturan proyek yang
relevan di `.cline/rules/`; jangan melakukan refactor pada modul yang tidak
terkait dengan permintaan.

## 1. Periksa konteks

- Baca `10-architecture.md`, `20-database.md`, `30-flet-ui.md`, dan
  `40-code-style.md`. Baca `15-model-layout.md` bila fitur memerlukan model.
- Periksa `model/`, `modules/app_main/`, `core/module_catalog.py`, dan satu
  modul terdekat yang sudah ada. Contoh: master data di
  `modules/master_data/product/`, dokumen di `modules/sales/invoice/`, laporan
  di `modules/accounting/general_ledger/`.
- Cocokkan implementasi dengan kondisi repository saat ini; jangan berasumsi
  file target dari rencana refactor sudah tersedia.
- Tentukan apakah fitur benar-benar membutuhkan tabel atau perubahan skema.
  Jangan mengubah model atau migrasi bila tabel yang diperlukan sudah ada.

## 2. Model dan migrasi (hanya jika skema perlu berubah)

- Tempatkan model di file domain sesuai `15-model-layout.md`, gunakan
  `Mapped[...]`, `mapped_column()`, `AuditMixin`, dan `BranchScopedMixin` bila
  relevan.
- Gunakan `Decimal` + `Numeric(18, 4)` untuk nilai uang/stok.
- Gunakan relationship bertipe string dan `back_populates`.
- Re-export model dari `model/__init__.py` hanya bila struktur paket tersebut
  sudah diterapkan atau termasuk lingkup permintaan.
- Panggil skill `/buat-migrasi` untuk menghasilkan dan meninjau migrasi. Jangan
  menerapkan migrasi ke database kecuali pengguna meminta.

## 3. Buat empat file modul

Buat di `modules/<nama_fitur>/` dengan nama dan tanggung jawab berikut:

| File | Tanggung jawab |
| --- | --- |
| `<nama_fitur>_state.py` | Dataclass plain Python; tanpa Flet atau SQLAlchemy |
| `<nama_fitur>_logic.py` | Business logic, validasi, query, transaksi, mutasi State |
| `<nama_fitur>_view.py` | UI Flet; meneruskan intent ke Logic; punya `render()` |
| `<nama_fitur>_coordinator.py` | Merakit State, Logic, View; implementasi `BaseModule` |

- Logic mewarisi `BaseLogic`, menetapkan `module_id`, dan memakai
  `get_db_session()` untuk session singkat.
- Query satu modul berada di `*_logic.py`; query lintas modul menggunakan
  helper stateless pada `<domain>_service.py`.
- Gunakan `AccessScope.apply(query, Model)` untuk query operasional dan
  `**scope.stamp()` saat membuat record operasional.
- Tulis operasi data melalui pola `_mutate()` dan pertahankan mapping error
  menjadi pesan pengguna yang sudah dipakai proyek.
- Gunakan snapshot/dataclass untuk data yang keluar dari session. Jangan
  menyimpan ORM instance detached di State.
- View tidak boleh berisi query atau aturan bisnis. Tampilkan loading,
  error, dan success dari State; gunakan konstanta `core/theme.py`.

## 4. Daftarkan modul

Modul baru harus konsisten pada tiga tempat:

1. `modules/app_main/app_main_coordinator.py` — daftarkan di kategori yang
   benar menggunakan `_spec(...)` atau `ModuleSpec(...)` sesuai constructor.
2. `core/module_catalog.py` — tambahkan `ModulePermissionSpec` dengan
   `module_id` yang sama; gunakan `READ_ONLY_ACTIONS` untuk laporan.
3. `<Feature>Logic.module_id` — pastikan nilainya sama dengan kedua registrasi
   tersebut.

Implementasikan permission dengan `self.can()` / `self._require()` dan ikuti
signature coordinator yang ada untuk meneruskan `scope` serta `permissions`.

## 5. Hasil dan verifikasi

- Terapkan perubahan pada file proyek bila pengguna meminta implementasi. Bila
  pengguna hanya meminta contoh, tampilkan setiap file secara lengkap dengan
  pembatas `# ---- file: path/file.py ----`.
- Jangan menyingkat kode dengan placeholder seperti `# ... kode lainnya`.
- Tambahkan atau jalankan test yang sesuai dengan perubahan; untuk pemeriksaan
  dasar gunakan:

  ```bash
  uv run python -c "import modules.<feature>.<feature>_coordinator"
  ```

- Verifikasi bahwa menu baru terdaftar, permission catalog tidak drift, dan
  aksi modul berjalan. Jalankan `uv run main.py` hanya bila sesuai dengan task
  dan lingkungan tersedia.
