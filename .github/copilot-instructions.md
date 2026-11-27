# Aturan & Standar Pengembangan Python & Custom ORM

## 1. Bahasa & Standar Penulisan Kode
- **Bahasa Komentar & Dokumentasi:** Gunakan **Bahasa Inggris** untuk seluruh komentar di dalam kode (`#`), *docstrings* (`""" ... """`), dan pesan *log*. (Gunakan Bahasa Indonesia hanya saat memberikan penjelasan di panel chat).
- **Standar Kode:** Patuhi standar penulisan **PEP 8** secara ketat (penamaan variabel *snake_case*, kelas *PascalCase*, konstanta *UPPER_CASE*, spasi, dan panjang baris maksimal).
- **Type Hinting:** Wajib menggunakan *type hints* (petunjuk tipe data seperti `-> str`, `-> int`, `user_id: int`) pada setiap pembuatan fungsi atau metode untuk memastikan kejelasan tipe data.

## 2. Arsitektur, Lingkungan, & Struktur Modul
- **Package & Runner (`uv`):** Selalu gunakan **`uv`** (`uv run`, `uv add`, `uvx`) untuk menjalankan skrip, tes, dan mengelola dependensi proyek. Jangan sarankan `pip install` atau aktivasi `venv` secara manual.
- **Prinsip Modul Terpisah (Modular):** Jangan menulis semua kode dalam satu file besar. Pisahkan logika berdasarkan tanggung jawabnya (Contoh: koneksi database di `database_manager.py`, konfigurasi di `database_config.py`, migrasi di `migrate.py`).
- **Gunakan Modul yang Sudah Ada:** Sebelum membuat fungsi atau kelas baru, **selalu periksa modul lain yang sudah ada di repository**. Lakukan *import* fungsi yang sudah tersedia alih-alih menduplikasi atau menulis ulang kode yang serupa.
- **Pencegahan Circular Import:** Hindari impor melingkar antar modul. Pastikan alur impor bersifat satu arah (dari modul spesifik/pendukung ke modul utama/eksekusi).

## 3. Penanganan Error & Keamanan (Error Handling)
- **Blok Try-Except Spesifik:** Hindari penggunaan *bare except* (`except:`). Selalu tangkap *exception* spesifik (misalnya menangkap `MassAssignmentError` atau *exception* database spesifik).
- **Pencatatan Error (Logging):** Gunakan modul `logging` standar Python untuk mencatat setiap *error* atau aktivitas penting, alih-alih hanya menggunakan `print()`.

---

## 4. Wajib Menggunakan Custom ORM (Eloquent-Style)
Untuk seluruh interaksi database (CRUD, query, migrasi, relasi), **dilarang keras** menggunakan kueri SQL mentah (`cursor.execute()`) secara langsung di file aplikasi utama. Selalu gunakan **Custom ORM** bawaan project ini dengan ketentuan teknis berikut:

### A. Multi-Database & Dynamic Switching
- Dukung perpindahan koneksi database secara *on-the-fly* menggunakan metode `.from_connection()` pada model jika diperlukan (Contoh: `User.from_connection("pg_connection").all()`).
- ORM mendukung multi-driver untuk SQLite, PostgreSQL, dan MySQL.

### B. Operasi CRUD & Mass Assignment
- Gunakan operasi instan seperti `Model.create(**kwargs)`, `Model.find(id)`, `user.save()`, `user.update()`, dan `user.delete()`.
- Patuhi atribut `fillable = [...]` pada model untuk perlindungan *Mass Assignment*.
- Manfaatkan *dirty tracking* (`get_dirty()`) secara otomatis agar *query* `UPDATE` hanya mengeksekusi kolom yang benar-benar berubah.

### C. Manajemen Transaksi (`DB.transaction`)
- Untuk operasi beruntun yang krusial, **wajib** menggunakan *Context Manager* transaksi:
  ```python
  with DB.transaction():
      # Operasi database di sini
      # Otomatis commit jika sukses, atau rollback jika terjadi Exception
  ```

### D. Fluent Query Builder & Method Chaining
- Gunakan *method chaining* bergaya *snake_case* atau *camelCase* untuk menyusun kueri:
  - **Filtering:** `.select()`, `.where()`, `.or_where()`, `.where_in()`, `.where_null()`
  - **Sorting & Limiting:** `.order_by()`, `.limit()` / `.take()`, `.offset()` / `.skip()`
  - **Pagination:** Gunakan `.paginate(per_page=15, page=1)` untuk mengembalikan struktur kamus metadata lengkap (`data`, `current_page`, `last_page`, `total`, dll.).

### E. Relasi & Eager Loading (Anti N+1)
- Definisikan dan gunakan relasi secara tepat:
  - **One-to-Many & Inverse:** `has_many` dan `belongs_to`.
  - **Many-to-Many (Pivot):** `belongs_to_many` lengkap dengan metode `.attach()`, `.detach()`, dan `.sync()`.
  - **Polymorphic:** `morph_many` dan `morph_to`.
- **Cegah N+1 Query:** Wajib menggunakan *Eager Loading* (`.with_relations("posts.comments")` atau alias `.with_("posts")`) saat memuat data berelasi dalam jumlah banyak.

### F. Siklus Hidup, Timestamps, & Soft Deletes
- Manfaatkan fitur otomatis *Timestamps* (`created_at`, `updated_at`).
- Untuk tabel yang mendukung *Soft Deletes*, gunakan modifier penjelajah seperti `.with_trashed()`, `.only_trashed()`, `.restore()`, atau `.force_delete()` dengan benar.

### G. Transformasi & Observers
- Terapkan *Accessors* & *Mutators* (`get_<attr>_attribute` / `set_<attr>_attribute`) untuk manipulasi atribut.
- Gunakan *Query Scopes* (`scope_<nama>()`) untuk *shortcut filter* kueri yang sering berulang.
- Pisahkan logika *lifecycle hooks* (`before_create`, `after_delete`, dll.) ke dalam kelas *Observer* terpisah.

- **Proteksi Submodule ORM:** Dilarang memodifikasi file apapun di dalam folder submodule `libs/custom_orm/` (sesuaikan nama foldernya). Anggap folder tersebut sebagai library *read-only*; perubahan inti ORM hanya dilakukan di repository utamanya.
