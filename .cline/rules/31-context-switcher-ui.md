---
disabled: true
---
# 31 — Context Switcher UI

## Tujuan

Menyediakan UI untuk switch context aktif:
- **Entity** (company)
- **Branch** (operational unit)
- **Group** (reporting group, untuk konsolidasi)

## Komponen

### Topbar Context Switcher

Di header aplikasi, ada 3 dropdown:

1. **Entity Dropdown** — daftar entitas yang user punya akses.
2. **Branch Dropdown** — daftar branch di entity aktif (jika mode branch).
3. **Group Dropdown** — daftar grup konsolidasi (jika mode group).

### Layout

    [Logo] [Entity ▼] [Branch ▼] [Group ▼]  [User ▼] [Logout]

Aturan:
- Entity dropdown selalu ada (default mode).
- Branch dropdown muncul jika entity dipilih.
- Group dropdown muncul jika user punya akses grup.

## Alur

### 1. Inisialisasi

Saat aplikasi dibuka:
1. Resolve user context default (entity pertama).
2. Set `context_manager.set(context)`.
3. Render topbar dengan context aktif.
4. Refresh semua modul.

### 2. Switch Entity

    def on_entity_change(entity_id: UUID) -> None:
        user_id = context_manager.get().user_id
        context = resolve_context(user_id, entity_id=entity_id)
        context_manager.set(context)
        app_main_coordinator.refresh_all_modules()
        app_main_coordinator.update_topbar(context)

### 3. Switch Branch

    def on_branch_change(branch_id: UUID) -> None:
        user_id = context_manager.get().user_id
        entity_id = context_manager.get().entity_id
        context = resolve_context(user_id, entity_id=entity_id, branch_id=branch_id)
        context_manager.set(context)
        app_main_coordinator.refresh_all_modules()
        app_main_coordinator.update_topbar(context)

### 4. Switch Group

    def on_group_change(group_id: UUID) -> None:
        user_id = context_manager.get().user_id
        context = resolve_context(user_id, group_id=group_id)
        context_manager.set(context)
        app_main_coordinator.refresh_all_modules()
        app_main_coordinator.update_topbar(context)

## Aturan

1. **Switch context** memicu refresh semua modul aktif.
2. **Switch context** dicatat di audit log.
3. **User tanpa akses** ke entity/branch/group → dropdown disabled.
4. **Group mode** = read-only — modul create/update/delete disabled.
5. **Context hilang** → fallback ke entity pertama yang user punya akses.
6. **Loading state** saat switch (query bisa lambat).

## Testing

Test wajib mencakup:
- Dropdown entity berisi entitas yang user punya akses.
- Switch entity → modul ter-refresh.
- Switch branch → modul ter-refresh.
- Switch group → modul read-only.
- User tanpa akses → dropdown disabled.
- Context switching tercatat di audit log.

## Referensi

- `11-context-switching.md` — konsep context switching.
- `30-flet-ui.md` — Flet 1.x rules.