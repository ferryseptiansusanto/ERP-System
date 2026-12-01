# Roadmap Refactoring Bertahap — Desktop ERP (Cline + DeepSeek)

Dokumen ini berisi panduan eksekusi refactoring bertahap untuk aplikasi **Desktop ERP Multi-Company, Multi-Branch, dan Multi-Group (PSAK 65 / IFRS 10)** menggunakan plugin **Cline** di VS Code dengan model **DeepSeek**.

---

## Struktur Direktori `.cline/` yang Direkomendasikan

Letakkan seluruh dokumen panduan ini di folder `.cline/` pada root proyek Anda (pindahkan `README.md` keluar dari `rules/` agar tidak membebani *system prompt* di setiap sesi chat):

```text
nama-proyek-anda/
└── .cline/
    ├── README.md                          # Dokumentasi panduan struktur (tidak dimuat ke prompt)
    ├── rules/                             # Aturan arsitektur & domain (00- sampai 41-)
    │   ├── 00-stack.md
    │   ├── 10-architecture.md
    │   ├── 11-context-switching.md
    │   ├── 15-model-layout.md
    │   ├── 16-model-group-consolidation.md
    │   ├── 20-database.md
    │   ├── 21-multi-currency.md
    │   ├── 22-intercompany.md
    │   └── 23-period-closing.md
    └── skills/                            # Prosedur tugas spesifik (/slash-command)
        └── buat-migrasi/
            └── SKILL.md
```

---

## Aturan Main Eksekusi (Workflow Cline + DeepSeek)

1. **Toggle Rules Sebelum Mulai Tugas:** Klik ikon timbangan (*Rules*) di bagian bawah panel chat Cline, aktifkan **hanya rules yang tercantum pada tahap yang sedang dikerjakan**, dan nonaktifkan sisanya agar *context window* DeepSeek tetap fokus dan hemat token.
2. **Satu Sesi Chat per Sub-Tugas:** Selalu buka *New Task* (chat baru) saat berpindah antar tahap atau antar sub-tugas besar agar riwayat percakapan lama tidak membingungkan model.
3. **Gunakan Plan Mode Sebelum Act Mode:** Minta Cline menganalisis file terkait dan menyusun daftar perubahan di **Plan Mode** terlebih dahulu. Setelah rencana sesuai, pindah ke **Act Mode** untuk mengeksekusi perubahan kode.
4. **Pisahkan Refactor Struktural dari Fitur Baru:** Jangan mencampur pemindahan file model (Tahap 2) dengan penambahan kolom/fitur baru agar verifikasi Alembic tetap bersih.

---

## Ringkasan Peta Jalan (6 Tahap)

| Tahap | Fokus Utama | Rules yang Diaktifkan | Verifikasi Kunci |
| :--- | :--- | :--- | :--- |
| **Tahap 1** | Audit & Fondasi Arsitektur | `00-stack.md`, `10-architecture.md` | App jalan (`uv run main.py`) & test lulus |
| **Tahap 2** | Pemecahan Model Database | `00-stack.md`, `15-model-layout.md`, `20-database.md` | Revisi Alembic `--autogenerate` kosong (0 diff) |
| **Tahap 3** | Multi-Company & Context Switching | `00-stack.md`, `10-architecture.md`, `11-context-switching.md`, `20-database.md` | Query terfilter `AccessScope` & Group mode read-only |
| **Tahap 4** | Struktur Grup & Kepemilikan | `00-stack.md`, `15-model-layout.md`, `16-model-group-consolidation.md`, `20-database.md` | Hitung effective ownership & deteksi siklus lulus |
| **Tahap 5** | Multi-Currency & Intercompany | `00-stack.md`, `20-database.md`, `21-multi-currency.md`, `22-intercompany.md` | Translasi 3 kurs & blokir konsolidasi jika selisih |
| **Tahap 6** | Period Closing & Konsolidasi PSAK 65 | `00-stack.md`, `16-model-group-consolidation.md`, `20-database.md`, `23-period-closing.md` | Closing 2 level, NCI, Goodwill & Snapshot terbentuk |

---

## Detail Eksekusi per Tahap

### Tahap 1 — Audit & Fondasi Arsitektur

* **Rules Aktif (ON):**
  * `00-stack.md`
  * `10-architecture.md`
* **Target Task Refactor:**
  * Audit seluruh repositori untuk menghapus pola yang dilarang (`async` / `AsyncSession`, custom ORM, tipe `float` pada nilai uang/stok, serta query database langsung di dalam `*_view.py` atau `*_state.py`).
  * Pastikan setiap modul di `modules/<feature>/` mematuhi kontrak 4-file (`<feature>_state.py`, `<feature>_logic.py`, `<feature>_view.py`, `<feature>_coordinator.py`).
  * Pastikan seluruh modul terdaftar konsisten di `modules/app_main/app_main_coordinator.py`, `core/module_catalog.py`, dan atribut `module_id` pada kelas Logic.
  * Standarisasi seluruh operasi tulis melalui wrapper `_mutate()` dengan `get_db_session()`.
* **Contoh Prompt Awal (Plan Mode):**
  > "Audit seluruh file di `core/` dan `modules/` berdasarkan aturan di `00-stack.md` dan `10-architecture.md`. Buat daftar pelanggaran arsitektur (seperti query DB di view/state, penggunaan float, ketidaksesuaian kontrak 4-file, atau mismatch `module_catalog.py`) dan susun urutan perbaikannya tanpa mengubah skema database."
* **Kriteria Selesai:**
  * `uv run main.py` berjalan lancar tanpa error.
  * `uv run pytest` seluruhnya lulus.

---

### Tahap 2 — Pemecahan Model Database (`model/models.py` → per Domain)

* **Rules Aktif (ON):**
  * `00-stack.md`
  * `15-model-layout.md`
  * `20-database.md`
* **Target Task Refactor:**
  * Buat `model/base.py` untuk menampung `Base`, `AuditMixin`, `BranchScopedMixin`, dan seluruh `Enum`.
  * Pecah `model/models.py` secara bertahap (satu domain per sub-tugas) ke dalam `auth.py`, `access.py`, `company.py`, `master_data.py`, `inventory.py`, `purchasing.py`, `sales.py`, `accounting.py`, dll.
  * Pastikan relasi lintas-file memakai `from __future__ import annotations` dan string target (`Mapped["Company"]`) untuk mencegah *circular import*.
  * Daftarkan seluruh kelas model di `model/__init__.py` (`__all__`) dan jadikan `model/models.py` sebagai façade kompatibilitas (`< 40` baris).
* **Contoh Prompt Awal (Plan Mode):**
  > "Berdasarkan `15-model-layout.md`, pecah `model/models.py` mulai dari pembuatan `model/base.py`, `model/auth.py`, dan `model/company.py` terlebih dahulu. Pastikan tidak ada perubahan DDL atau nama tabel."
* **Kriteria Selesai:**
  * `uv run python -c "from model import Base; print(len(Base.metadata.tables))"` menghasilkan jumlah tabel yang sama persis.
  * `uv run alembic revision --autogenerate -m "verify_no_changes"` menghasilkan file revisi kosong (hapus file revisi uji ini setelah diverifikasi).
  * `uv run pytest` lulus.

---

### Tahap 3 — Multi-Company & Context Switching

* **Rules Aktif (ON):**
  * `00-stack.md`
  * `10-architecture.md`
  * `11-context-switching.md`
  * `20-database.md`
* **Target Task Refactor:**
  * Implementasikan `AppContext` dan `ContextManager` di `core/context.py` beserta tabel preferensi di `model/context.py`.
  * Pastikan setiap modul operasional mewajibkan `AccessScope` (`scope.apply(query, Model)`) dan `scope.stamp()` / `scope.stamp_company()` saat membuat data baru.
  * Hapus seluruh penerimaan parameter `company_id` atau `entity_id` dari input/form pengguna; wajib ambil dari `context_manager.get()`.
  * Terapkan pembatasan *read-only* saat `context.is_group_mode()` bernilai `True` dan catat setiap perpindahan context ke audit log.
* **Contoh Prompt Awal (Plan Mode):**
  > "Implementasikan `core/context.py` dan audit seluruh modul operasional di `modules/` agar menggunakan `context_manager` dan `AccessScope` sesuai kontrak di `11-context-switching.md` dan `20-database.md`."
* **Kriteria Selesai:**
  * Test unit untuk context kosong (`RuntimeError`), user tanpa akses (`ValueError`), filter otomatis saat switch entity/branch, dan penolakan operasi tulis pada mode Group seluruhnya lulus.

---

### Tahap 4 — Struktur Grup & Kepemilikan (PSAK 65)

* **Rules Aktif (ON):**
  * `00-stack.md`
  * `15-model-layout.md`
  * `16-model-group-consolidation.md`
  * `20-database.md`
* **Target Task Refactor:**
  * Buat model `ReportingGroup`, `Shareholder`, `Ownership`, dan `GroupMembership` di `model/group.py` beserta enum pendukung (`LegalForm`, `GroupType`) di `model/base.py`.
  * Tambahkan `CheckConstraint` dan `UniqueConstraint` sesuai spesifikasi (mis. `LEGAL` wajib memiliki `parent_entity_id`, `MANAGERIAL` wajib `NULL`).
  * Buat migrasi Alembic dan tinjau manual sebelum dijalankan.
  * Implementasikan layanan perhitungan kepemilikan berjenjang (*direct_pct*, *effective_pct*, *control_pct*, `has_control`), agregasi *multiple path*, dan deteksi siklus (*circular ownership*).
* **Contoh Prompt Awal (Plan Mode):**
  > "Buat model domain grup dan kepemilikan di `model/group.py` sesuai `16-model-group-consolidation.md`, daftarkan di `model/__init__.py`, dan siapkan skrip migrasi Alembic beserta unit test untuk validasi constraint."
* **Kriteria Selesai:**
  * Migrasi upgrade dan downgrade berjalan bersih pada database uji.
  * Unit test perhitungan kepemilikan berjenjang (`A -> B -> C`), deteksi siklus, dan multi-path lulus.

---

### Tahap 5 — Multi-Currency & Intercompany Elimination

* **Rules Aktif (ON):**
  * `00-stack.md`
  * `20-database.md`
  * `21-multi-currency.md`
  * `22-intercompany.md`
* **Target Task Refactor:**
  * Buat model `ExchangeRate` di `model/consolidation.py` serta `IntercompanyAccount` dan `IntercompanyTransaction` di `model/intercompany.py`.
  * Terapkan pencatatan mata uang transaksi (`currency`, `amount`) dan konversi ke mata uang fungsional entitas (`amount_in_base_ccy`).
  * Implementasikan fungsi translasi konsolidasi menggunakan `Decimal` (`CLOSING` untuk neraca, `AVERAGE` untuk laba rugi, `HISTORICAL` untuk ekuitas) dengan selisih masuk ke `translation_reserve` di ekuitas.
  * Implementasikan penandaan pasangan transaksi intercompany (`from_entity_id`, `to_entity_id`), validasi rekonsiliasi sebelum konsolidasi (blokir jika selisih), dan eliminasi otomatis.
* **Contoh Prompt Awal (Plan Mode):**
  > "Implementasikan layanan translasi multi-currency (`21-multi-currency.md`) dan modul rekonsiliasi serta eliminasi intercompany (`22-intercompany.md`) menggunakan `Decimal` tanpa `float`."
* **Kriteria Selesai:**
  * Unit test translasi 3 jenis kurs, masuknya selisih kurs ke ekuitas, pemblokiran konsolidasi saat rekonsiliasi intercompany selisih, dan eliminasi otomatis lulus.

---

### Tahap 6 — Period Closing (2 Level) & Konsolidasi PSAK 65

* **Rules Aktif (ON):**
  * `00-stack.md`
  * `16-model-group-consolidation.md`
  * `20-database.md`
  * `23-period-closing.md`
* **Target Task Refactor:**
  * Buat model `PeriodClosing`, `ConsolidationSnapshot`, `Acquisition`, `Goodwill`, dan `NciCalculation` di `model/consolidation.py`.
  * Implementasikan alur *closing* 2 level: `close_entity_period` (validasi tidak ada transaksi `OPEN`/dokumen `DRAFT`) dan `close_group_period` (validasi seluruh anggota entitas sudah `CLOSED`).
  * Terapkan penguncian status (`CLOSED` hanya menerima jurnal penyesuaian; `LOCKED` tidak dapat diubah sama sekali) serta mekanisme *restatement* pada periode berikutnya.
  * Implementasikan perhitungan **NCI** (jika kepemilikan `< 100%`), **Goodwill** di level konsolidasi, penyimpanan **ConsolidationSnapshot**, dan penyusunan laporan keuangan konsolidasi PSAK 65.
* **Contoh Prompt Awal (Plan Mode):**
  > "Bangun alur period closing 2 level dan penyimpanan snapshot konsolidasi sesuai `23-period-closing.md` dan `16-model-group-consolidation.md`, lengkap dengan validasi status `OPEN`/`CLOSED`/`LOCKED`."
* **Kriteria Selesai:**
  * Closing grup otomatis ditolak jika ada satu entitas anggota yang masih `OPEN`.
  * Snapshot kepemilikan & saldo tersimpan permanen saat grup ditutup, dan seluruh suite `uv run pytest` lulus.
