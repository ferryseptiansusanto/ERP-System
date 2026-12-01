---
disabled: true
---
# 53 — Review Prompt Template

Copy template ini saat user minta review hasil task/epic.

---

## PROMPT

Lakukan REVIEW terhadap hasil Task [TASK-ID] / Epic [X.Y].

### Yang Harus Di-review
- Diff kode (file yang diubah)
- Test yang ditulis
- Apakah DoD terpenuhi
- Apakah ada regresi
- Apakah mengikuti coding convention (`40-code-style.md`)
- Apakah ada security issue
- Apakah ada performance issue
- Apakah ada edge case yang terlewat

### Format Review

    ## REVIEW — TASK [ID]

    ### Ringkasan
    [1-2 paragraf]

    ### Kesesuaian dengan DoD
    - [ ] DoD 1: [OK/TIDAK OK] — [alasan]
    - [ ] DoD 2: [OK/TIDAK OK] — [alasan]

    ### Kualitas Kode
    - [OK/MASALAH]: [detail]

    ### Test
    - Coverage: [X]%
    - Edge case: [OK/MISSING]

    ### Security
    - [OK/MASALAH]: [detail]

    ### Performance
    - [OK/MASALAH]: [detail]

    ### Rekomendasi
    - [ ] APPROVE
    - [ ] APPROVE DENGAN CATATAN
    - [ ] REJECT — alasan: [...]

### Aturan
- Review jujur, jangan asal approve.
- Jika ada masalah, sebutkan file:line.
- Jika approve, sebutkan alasan.
- Jika reject, sebutkan apa yang harus diperbaiki.

MULAI REVIEW.