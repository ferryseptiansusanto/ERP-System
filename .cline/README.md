# Cline Rules & Instructions

Folder ini berisi aturan, konvensi, dan instruksi untuk AI coding agent (Cline)
yang mengerjakan proyek ERP Multi-Company, Multi-Branch, Multi-Group.

## Tujuan

Rules ini menggambarkan **target ideal** arsitektur dan konvensi proyek.
Saat refactor, Cline harus mengikuti rules ini — bukan kondisi aktual kode.

## Urutan Baca (Wajib)

Sebelum mengerjakan task apa pun, Cline wajib membaca file berikut **berurutan**:

### Fondasi
1. `00-stack.md`
2. `01-project-goal.md`
3. `10-architecture.md`
4. `11-context-switching.md`

### Model & Database
5. `15-model-layout.md`
6. `16-model-group-consolidation.md`
7. `20-database.md`
8. `21-multi-currency.md`
9. `22-intercompany.md`
10. `23-period-closing.md`
11. `24-ownership-consolidation.md`

### UI & Style
12. `30-flet-ui.md`
13. `31-context-switcher-ui.md`
14. `40-code-style.md`
15. `41-testing.md`

### Eksekusi Cline
16. `50-cline-execution.md`
17. `51-task-prompt-template.md`
18. `52-gate-prompt-template.md`
19. `53-review-prompt-template.md`

### Skills (On-Demand)

Skills are task-specific instructions. Load only the relevant skill when its
task is requested; do not read every skill as a prerequisite for unrelated work.

- `../skills/buat-modul/SKILL.md` — scaffold and implement a feature module.
- `../skills/buat-migrasi/SKILL.md` — generate and review an Alembic migration.
- `../skills/buat-model/SKILL.md` — create a SQLAlchemy 2.0 model.
- `../skills/buat-seeder/SKILL.md` — create idempotent development and test seed data.
- `../skills/buat-service/SKILL.md` — create cross-module query helpers.
- `../skills/buat-test/SKILL.md` — create pytest tests for modules and models.