---
name: buat-test
description: Buat test pytest untuk modul atau model. Gunakan saat menambahkan atau memperbarui pengujian otomatis pada proyek.
---
Buatkan file test menggunakan `pytest` untuk modul atau model yang saya sebutkan.

Ketentuan:
1. Gunakan fixture `db_session` dari `tests/conftest.py` jika membutuhkan database.
2. Gunakan `factory_boy` di folder `tests/factories/` untuk membuat data dummy.
3. Tulis 3 skenario:
   - Happy path (skenario normal berhasil).
   - Edge case (nilai batas, kosong, dll).
   - Negative case (harus memunculkan `ValueError` atau `IntegrityError`).
4. Pastikan semua test bisa dijalankan otomatis dengan `uv run pytest`.
5. Jangan menyingkat kode test.
