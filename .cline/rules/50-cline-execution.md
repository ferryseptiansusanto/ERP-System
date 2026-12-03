---
disabled: true
---
# 50 — Cline Execution Rules

## Tujuan

Panduan untuk AI coding agent (Cline) saat mengeksekusi task di proyek ini.
Tujuan: **konsisten, terukur, dan tidak merusak kode yang sudah ada.**

## Aturan Eksekusi (Non-Negotiable)

### 1. Satu Task per Prompt
- Kerjakan **satu task** per prompt. Jangan lompat.
- Jangan kerjakan task berikutnya sebelum task sekarang DONE dan di-approve.

### 2. Setiap Task Wajib Punya
- (a) File yang diubah (daftar lengkap)
- (b) Test (unit/integration) yang ditulis BERSAMAAN dengan kode
- (c) Bukti DoD (test pass, screenshot, query result)
- (d) Catatan risiko (jika ada)

### 3. Jangan Mengubah di Luar Scope
- Jangan refactor file di luar task.
- Jangan ubah konfigurasi global tanpa izin.
- Jangan hapus kode yang tidak terkait task.
- Jangan "opportunistic refactor" — simpan untuk task terpisah.

### 4. Jika Butuh Keputusan Desain
- BERHENTI. Jangan berasumsi.
- Tulis pertanyaan spesifik.
- Tunggu jawaban user.

### 5. Semua Perubahan via Migrasi
- Jangan edit database manual.
- Semua perubahan skema via migration file.
- Setiap migrasi wajib punya `up()` dan `down()` (rollback).
- Migrasi wajib idempotent jika memungkinkan.

### 6. Test Wajib
- Setiap task wajib ada test.
- Test harus mencakup: happy path, edge case, negative case.
- Test harus bisa dijalankan otomatis (CI).
- Jika test gagal, fix dulu sebelum lanjut.

### 7. Commit
- Satu task = satu commit (atau beberapa commit kecil).
- Format commit: `[TASK-ID] deskripsi singkat`
- Contoh: `[T0.1.2] enforce company_id non-nullable in stock_moves`

### 8. Laporan Setelah Task

Setiap task selesai, laporkan dengan format:

    ## TASK [ID] — [JUDUL]

    ### File Diubah
    - path/file1 (baris X-Y)
    - path/file2 (baris X-Y)

    ### Test Ditulis
    - test/file1_test (test case A, B, C)
    - Hasil: PASS/FAIL

    ### Bukti DoD
    - [ ] DoD 1: [bukti]
    - [ ] DoD 2: [bukti]

    ### Risiko
    - [risiko yang diketahui]

    ### Catatan
    - [catatan tambahan]

    ### Status: DONE / BLOCKED / NEED CLARIFICATION

## Larangan

- ❌ Jangan mengerjakan lebih dari satu task per prompt.
- ❌ Jangan mengubah file di luar scope task.
- ❌ Jangan berasumsi jika desain belum jelas — tanya.
- ❌ Jangan edit database manual.
- ❌ Jangan hapus test yang sudah ada.
- ❌ Jangan skip test.
- ❌ Jangan commit tanpa test pass.
- ❌ Jangan lanjut task berikutnya tanpa approval.

## Urutan Kerja

1. Baca dokumen wajib (rules yang relevan).
2. Konfirmasi task yang akan dikerjakan.
3. Tulis test dulu (TDD) — atau bersamaan.
4. Implementasi.
5. Jalankan test.
6. Jika gagal → fix → ulangi.
7. Laporkan hasil (format di atas).
8. Tunggu approval.
9. Lanjut task berikutnya.

## Kapan Harus Berhenti & Tanya

Berhenti dan tanya jika:
- Dokumen desain tidak ada / tidak jelas.
- Task butuh keputusan yang belum ada di dokumen.
- Ada konflik antara dokumen dan task.
- Test gagal dan tidak bisa fix dalam 3 iterasi.
- Butuh akses ke file/data yang tidak tersedia.
- Menemukan bug di luar scope task (laporkan, jangan fix).

## Format Pertanyaan (Jika BLOCKED)

    ## BLOCKED — TASK [ID]

    ### Masalah
    [deskripsi masalah]

    ### Yang Sudah Dicoba
    [apa yang sudah dilakukan]

    ### Pertanyaan
    1. [pertanyaan spesifik]
    2. [pertanyaan spesifik]

    ### Opsi (jika ada)
    - Opsi A: [konsekuensi]
    - Opsi B: [konsekuensi]

    ### Rekomendasi
    [rekomendasi saya]