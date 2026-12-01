---
name: buat-service
description: Buat helper domain *_service.py untuk query lintas modul. Gunakan saat sebuah modul perlu mengambil data dari domain lain menggunakan session dan scope yang diberikan.
---
Buatkan file `*_service.py` untuk menampung query lintas modul (cross-module queries).

Ketentuan:
1. Fungsi harus stateless (tidak menyimpan state, hanya menerima argumen).
2. Wajib menerima parameter `session: Session` dari luar.
3. Wajib menerapkan `scope.apply(query, Model)` jika query bersifat operasional.
4. Kembalikan data dalam bentuk dataclass snapshot (jangan return ORM object mentah).
5. Gunakan `select()` atau `session.query()` dengan eager loading (`joinedload` / `selectinload`) jika memuat relasi.
