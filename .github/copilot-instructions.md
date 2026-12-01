# Aturan & Standar Pengembangan Python, SQLAlchemy & Flet

> Aturan rinci ada di `.cline/rules/` (`00-stack`, `10-architecture`,
> `20-database`, `30-flet-ui`, `40-code-style`) dan workflow di
> `.cline/workflows/`. Dokumen ini adalah ringkasan yang harus konsisten
> dengannya.

## 1. Bahasa & Standar Penulisan Kode
- **Bahasa Komentar & Dokumentasi:** Gunakan **Bahasa Inggris** untuk seluruh komentar di dalam kode (`#`), *docstrings* (`""" ... """`), dan pesan *log*. (Gunakan Bahasa Indonesia hanya saat memberikan penjelasan di panel chat).
- **Standar Kode:** Patuhi standar penulisan **PEP 8** secara ketat (penamaan variabel *snake_case*, kelas *PascalCase*, konstanta *UPPER_CASE*, spasi, dan panjang baris maksimal).
- **Type Hinting:** Wajib menggunakan *type hints* (petunjuk tipe data seperti `-> str`, `-> int`, `user_id: int`) pada setiap pembuatan fungsi atau metode untuk memastikan kejelasan tipe data.

## 2. Arsitektur, Lingkungan, & Struktur Modul
- **Package & Runner (`uv`):** Selalu gunakan **`uv`** (`uv run`, `uv add`, `uvx`) untuk menjalankan skrip, tes, dan mengelola dependensi proyek. Jangan sarankan `pip install` atau aktivasi `venv` secara manual.
- **Prinsip Modul Terpisah (Modular):** Jangan menulis semua kode dalam satu file besar. Pisahkan logika berdasarkan tanggung jawabnya: engine & session di `core/database.py`, model per domain di `model/` (`base`, `auth`, `access`, `company`, `master_data`, `inventory`, `purchasing`, `sales`, `accounting`), migrasi di `alembic/versions/`, dan logika fitur di `modules/<fitur>/` (pola `_state`, `_logic`, `_view`, `_coordinator`).
- **Gunakan Modul yang Sudah Ada:** Sebelum membuat fungsi atau kelas baru, **selalu periksa modul lain yang sudah ada di repository**. Lakukan *import* fungsi yang sudah tersedia alih-alih menduplikasi atau menulis ulang kode yang serupa.
- **Pencegahan Circular Import:** Hindari impor melingkar antar modul. Pastikan alur impor bersifat satu arah (dari modul spesifik/pendukung ke modul utama/eksekusi).

## 3. Penanganan Error & Keamanan (Error Handling)
- **Blok Try-Except Spesifik:** Hindari penggunaan *bare except* (`except:`). Selalu tangkap *exception* spesifik: `ValueError` untuk kegagalan validasi yang menghadap pengguna, `IntegrityError` untuk pelanggaran constraint, dan `OperationalError` untuk gangguan koneksi.
- **Pencatatan Error (Logging):** Gunakan modul `logging` standar Python untuk mencatat setiap *error* atau aktivitas penting, alih-alih hanya menggunakan `print()`.

---

## 4. Wajib Menggunakan SQLAlchemy 2.x (Bukan Custom ORM)

Seluruh interaksi database memakai **SQLAlchemy 2.0 declarative** (`Mapped[...]` + `mapped_column()`, gaya `select()`), dengan `Session` **sinkron** dan driver **`psycopg` (PostgreSQL)**. Model berada di paket `model/`, dipecah satu file per domain. Tidak ada custom ORM Eloquent-style di repo ini (`libs/` kosong), sehingga `Model.create()`, `DB.transaction()`, `fillable`, `has_many()`, atau `.with_relations()` **tidak boleh** dipakai maupun ditambahkan.

### A. Engine & Session
- Satu-satunya engine ada di `core/database.py` (`create_engine` sinkron + driver `psycopg`). Jangan membuat engine atau session factory baru.
- Gunakan context manager `get_db_session()`; dilarang memanggil `session.commit()`, `session.rollback()`, atau `session.close()` manual.
- Dilarang memakai `create_async_engine` / `AsyncSession`; seluruh layer persistensi bersifat sinkron.

### B. Model & Operasi CRUD
- Model mewarisi `AuditMixin, Base`; dokumen operasional menambahkan `BranchScopedMixin`.
- Gunakan `Mapped[...]` + `mapped_column(...)`. Nilai uang/stok memakai `Numeric(18, 4)` + `Decimal`; `float` dilarang.
- Tambah: `session.add(Model(...))`. Baca: `session.get(Model, pk)` atau `session.query(Model)`. Ubah: set atribut objek hasil fetch. Hapus: `session.delete(obj)`.
- Setiap perubahan skema wajib diikuti revisi Alembic baru.

### C. Transaksi
- Satu aksi bisnis = satu blok `with get_db_session() as session:`. Context manager meng-commit hanya jika ada perubahan dan rollback saat exception.
- Operasi lintas tabel yang harus atomik diselesaikan dalam blok yang sama.
- Jangan menyimpan `session` di `self` atau membukanya melewati callback UI.

### D. Query Builder SQLAlchemy
- Susun kueri dengan `session.query(Model).filter(...)`, `or_()`, `in_()`, `is_(None)`, `ilike()`, `order_by()`, `.limit()`, `.offset()`.
- Agregasi memakai `func.sum` / `func.count`, bukan menjumlahkan seluruh baris di Python.
- Dilarang SQL mentah: `text()` dengan f-string, cursor API, atau `engine.execute()`.

### E. Relasi & Eager Loading (Anti N+1)
- Relasi dideklarasikan dengan `relationship(..., back_populates=...)` dan target string (`Mapped["Other"]`) di file domain yang sesuai.
- Wajib *eager loading* untuk relasi yang dirender: `.options(joinedload(Model.rel))`.
- Query lintas modul memakai fungsi di `<domain>_service.py` yang menerima `session: Session` (mis. `inventory_service.get_on_hand`), bukan duplikasi kueri.

### F. Scoping, Timestamps, & Status
- Query operasional wajib difilter `scope.apply(query, Model)`; insert baru wajib menyalin `**scope.stamp()`.
- Timestamp (`created_at`, `updated_at`) dan `is_active` sudah disediakan `AuditMixin`; jangan mendefinisikan ulang.
- Perubahan status dokumen memakai enum `DocumentStatus` dari `model/base.py`.

### G. Lapisan Logika & Permission
- Query hanya boleh berada di `*_logic.py` atau `<domain>_service.py`, tidak pernah di `*_view.py` / `*_state.py`.
- Transaksi tulis dibungkus `_mutate()`: `ValueError` untuk pesan pengguna, `IntegrityError` untuk pelanggaran constraint, `logger.exception` untuk sisanya.
- Set `module_id` pada logic dan gunakan `self.can()` / `self._require()`; daftarkan modul di `core/module_catalog.py`.
- Proyek ini **tidak** memakai layer Repository. Ikuti pola `*_logic.py` + `<domain>_service.py` yang sudah ada.
