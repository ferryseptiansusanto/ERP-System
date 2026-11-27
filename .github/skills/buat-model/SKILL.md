---
name: buat-model
description: Membuat kelas Model baru sesuai standar Custom ORM Eloquent-style proyek ini.
disable-model-invocation: true
---
Buatkan kelas Model baru berdasarkan nama entitas dan atribut yang saya berikan. 

Pastikan kode yang dihasilkan:
1. Memeriksa struktur base Model yang sudah ada di repository agar import dan inheritance akurat.
2. Mendefinisikan `fillable` dengan lengkap untuk keamanan Mass Assignment.
3. Menyertakan relasi (`has_many`, `belongs_to`, dll.), *Query Scopes*, serta *Accessors/Mutators* yang relevan jika diminta.
4. Menggunakan komentar dan docstring dalam Bahasa Inggris serta type hints yang lengkap.

