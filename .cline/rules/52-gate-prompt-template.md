---
disabled: true
---
# 52 — Gate Prompt Template

Copy template ini setelah epic/fase selesai, untuk memastikan semua task
benar-benar selesai sebelum lanjut.

---

## PROMPT

Epic [Epic X.Y] / Fase [X] selesai. Lakukan GATE CHECK.

### Checklist Gate
- [ ] Semua task di epic/fase ini DONE
- [ ] Semua test pass
- [ ] Tidak ada TODO/FIXME tersisa
- [ ] Linter pass
- [ ] Coverage minimal [X]%
- [ ] Tidak ada regresi di test lama
- [ ] Dokumentasi diupdate (jika perlu)
- [ ] Migrasi punya down() (rollback)

### Yang Harus Dilaporkan
1. Daftar task yang selesai (dengan status)
2. Hasil test (pass/fail, coverage)
3. Bukti DoD per task
4. Apakah checklist gate terpenuhi?
5. Risiko yang tersisa
6. Rekomendasi: lanjut / fix dulu / butuh keputusan

### Aturan
- Jangan lanjut ke epic/fase berikutnya sebelum gate disetujui.
- Jika ada yang tidak terpenuhi, sebutkan spesifik.
- Jangan menutupi kegagalan test.

MULAI GATE CHECK.