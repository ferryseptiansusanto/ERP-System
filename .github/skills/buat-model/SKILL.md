---
name: buat-model
description: Membuat kelas Model baru sesuai standar Custom ORM Eloquent-style proyek ini.
disable-model-invocation: true
---
Buatkan model SQLAlchemy baru berdasarkan nama entitas dan atribut yang saya berikan.

Pastikan kode yang dihasilkan:
1. Memeriksa paket `model/` (`base.py`, domain terkait, dan `__init__.py`) agar import, `Base`, `AuditMixin`, `BranchScopedMixin`, dan enum yang sudah ada dipakai ulang dengan akurat.
2. Menulis kolom dengan `Mapped[...]` + `mapped_column(...)`; uang/stok memakai `Numeric(18, 4)` dan `Decimal`, bukan `float`.
3. Menyertakan `__tablename__` yang jelas dan `relationship(..., back_populates=...)` dua arah; tidak ada `fillable`, `has_many()`, atau accessor/mutator gaya Eloquent.
4. Menggunakan komentar dan docstring dalam Bahasa Inggris serta type hints yang lengkap.
5. Mengingatkan bahwa perubahan skema wajib diikuti revisi Alembic baru (`uv run alembic revision --autogenerate -m "..."`).

