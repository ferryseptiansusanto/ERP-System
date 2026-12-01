---
name: buat-seeder
description: Buat seeder idempotent untuk data development dan testing pada database. Gunakan saat menyiapkan data perusahaan, grup konsolidasi, ownership, produk, partner, atau warehouse.
---
Buatkan script seeder (Python) untuk mengisi database dengan data testing.

Ketentuan:
1. Gunakan `get_db_session()` dari `core/database.py`.
2. Buat data minimal:
   - 3 Perusahaan (Company A, B, C).
   - 2 Grup Konsolidasi (Grup 1, Grup 2).
   - Ownership berjenjang (A memiliki 80% B, B memiliki 100% C).
   - Beberapa Produk, Partner, dan Warehouse.
3. Pastikan seeder bersifat idempotent (bisa dijalankan berkali-kali tanpa error duplikat).
4. Gunakan `Decimal` untuk nilai uang.
