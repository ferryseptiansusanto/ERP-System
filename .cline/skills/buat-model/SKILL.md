---
name: buat-model
description: Buat model SQLAlchemy 2.0 untuk entitas baru. Gunakan saat menambahkan model, kolom, relasi, constraint, atau index ke model database.
---
Buatkan kelas Model baru berdasarkan nama entitas dan atribut yang saya berikan.

Pastikan kode yang dihasilkan:
1. Berada di file domain yang sesuai di dalam folder `model/` (lihat `15-model-layout.md`).
2. Menggunakan sintaks SQLAlchemy 2.0 (`Mapped[...]`, `mapped_column()`).
3. Mewarisi `Base` dan `AuditMixin` (serta `BranchScopedMixin` jika tabel operasional).
4. Mendefinisikan relasi dengan `back_populates` dan string target (misal `Mapped["Company"]`).
5. Menyertakan constraint (UniqueConstraint, CheckConstraint) dan index jika diminta.
6. Menggunakan komentar dan docstring dalam Bahasa Inggris serta type hints yang lengkap.
7. Langsung mengekspor kelas tersebut di `model/__init__.py`.

Tampilkan kode file model secara utuh, dan ingatkan saya untuk menjalankan
`uv run alembic revision --autogenerate -m "create_table_x"`.
