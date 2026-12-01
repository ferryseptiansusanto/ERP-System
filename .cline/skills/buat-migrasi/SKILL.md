---
name: buat-migrasi
description: Buat dan tinjau revisi migrasi database Alembic untuk perubahan model SQLAlchemy. Gunakan saat tabel, kolom, constraint, index, atau tipe database berubah.
---

# Membuat migrasi Alembic

Gunakan skill ini untuk perubahan skema SQLAlchemy. Jika skema tidak berubah,
jangan membuat migrasi. Ikuti `.cline/rules/20-database.md` dan
`.cline/rules/15-model-layout.md`.

## 1. Periksa konteks dan kesiapan

- Baca model dan migration `env.py` yang aktual; jangan mengasumsikan struktur
  target sudah diterapkan.
- Pastikan `alembic/env.py` mengimpor semua model ke dalam `Base.metadata`.
  Jika model sudah dipecah per domain, gunakan barrel `model/__init__.py`.
- Periksa `alembic heads` dan revisi terakhir di `alembic/versions/` agar
  revision baru mengikuti graph yang benar.
- Pastikan `DATABASE_URL` tersedia dari `.env`. Jangan menampilkan atau
  mencatat nilainya.
- Jangan mengubah revisi lama yang sudah ada. Buat revisi baru untuk koreksi.

## 2. Generate revisi

Gunakan pesan singkat dan deskriptif dengan `snake_case`, satu perubahan logis
per revisi:

```bash
uv run alembic revision --autogenerate -m "add_product_barcode"
```

Autogenerate adalah draft; jangan langsung menganggap hasilnya benar.

## 3. Tinjau revisi sebelum menerapkan

Periksa file baru di `alembic/versions/`, khususnya:

- Operasi upgrade dan `downgrade()` saling membatalkan dengan benar.
- Foreign key memiliki `ondelete` yang sesuai dengan model.
- Kolom non-null baru pada tabel berisi data memiliki `server_default` atau
  strategi backfill yang aman.
- Unique/partial index dan `UniqueConstraint` sesuai maksud skema.
- Enum dibuat/dihapus dengan benar untuk PostgreSQL.
- Tidak ada drop/create yang tidak berhubungan akibat metadata drift.
- Migrasi tidak menghapus atau mengubah data secara tak terduga.

Jika autogenerate membuat operasi merusak data atau maksud skemanya tidak jelas,
hentikan dan konfirmasi pendekatan dengan pengguna sebelum menyunting migrasi.

## 4. Backfill data

Untuk rename kolom atau perubahan menjadi non-null:

1. Buat kolom baru nullable terlebih dahulu bila diperlukan.
2. Lakukan backfill dalam revisi terpisah, dengan parameter terikat dan batch
   untuk tabel besar.
3. Setelah data tervalidasi, tegakkan `nullable=False` atau hapus kolom lama
   dalam revisi berikutnya.

Jangan menyisipkan nilai pengguna melalui string SQL yang dirangkai. Gunakan
operasi Alembic dan parameter SQLAlchemy yang terikat.

## 5. Verifikasi dan penerapan

- Jalankan `uv run alembic check` bila database pengembangan tersedia untuk
  memastikan model dan skema sinkron.
- Jalankan test migrasi bila tersedia, termasuk upgrade dan downgrade pada
  database test.
- **Jangan menjalankan `uv run alembic upgrade head` atau downgrade ke database
  pengguna/produksi kecuali pengguna secara eksplisit meminta penerapan.**
- Bila diminta menerapkan, konfirmasi target environment bila belum jelas,
  lalu gunakan:

  ```bash
  uv run alembic upgrade head
  ```

- Jangan memakai `Base.metadata.create_all()` untuk menggantikan migrasi dan
  jangan menjalankan SQL DDL manual pada database produksi.
