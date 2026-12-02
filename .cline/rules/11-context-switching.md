---
disabled: true
---
# 11 — Context Switching: Entity, Branch, Group

## Tujuan

ERP multi-company membutuhkan **context aktif** yang menentukan:
- Data company/entity mana yang dilihat.
- Data branch mana yang dilihat.
- Data group mana yang dilihat (untuk konsolidasi).

Context ini **wajib** di-resolve dari user session, **bukan** dari request body.

## Konsep

### Context Fields

| Field | Tipe | Keterangan |
| --- | --- | --- |
| `user_id` | UUID | User yang login |
| `entity_id` | UUID \| None | Legal entity aktif (company) |
| `branch_id` | UUID \| None | Branch aktif (operational unit) |
| `group_id` | UUID \| None | Reporting group aktif (untuk konsolidasi) |
| `permissions` | EffectivePermissions | Permission user pada context ini |

### Mode Context

| Mode | entity_id | branch_id | group_id | Use Case |
| --- | --- | --- | --- | --- |
| **Entity** | ✅ | ❌ | ❌ | Operasional company-level (master data) |
| **Branch** | ✅ | ✅ | ❌ | Operasional branch-level (dokumen, stok) |
| **Group** | ❌ | ❌ | ✅ | Laporan konsolidasi (read-only) |

## Implementasi

### `core/context.py`

    from __future__ import annotations

    from dataclasses import dataclass
    from uuid import UUID

    from core.access_scope import AccessScope
    from core.permissions import EffectivePermissions


    @dataclass(frozen=True)
    class AppContext:
        """Active context for the current user session."""

        user_id: UUID
        entity_id: UUID | None
        branch_id: UUID | None
        group_id: UUID | None
        permissions: EffectivePermissions

        def to_scope(self) -> AccessScope | None:
            """Convert context to AccessScope for query filtering."""
            if self.entity_id is None and self.branch_id is None:
                return None
            return AccessScope(
                company_id=self.entity_id,
                branch_id=self.branch_id,
            )

        def is_group_mode(self) -> bool:
            """True if context is group-level (consolidation view)."""
            return self.group_id is not None and self.entity_id is None

        def is_branch_mode(self) -> bool:
            """True if context is branch-level (operational)."""
            return self.branch_id is not None


    class ContextManager:
        """Singleton manager for active context."""

        _instance: ContextManager | None = None
        _context: AppContext | None = None

        def __new__(cls) -> ContextManager:
            if cls._instance is None:
                cls._instance = super().__new__(cls)
            return cls._instance

        def set(self, context: AppContext) -> None:
            self._context = context

        def get(self) -> AppContext:
            if self._context is None:
                raise RuntimeError("Context not initialized")
            return self._context

        def clear(self) -> None:
            self._context = None


    context_manager = ContextManager()

### Middleware / Resolver

Context di-resolve saat:
1. User login → set context default (entity pertama yang diakses).
2. User switch context → update context.
3. Setiap request → context di-inject ke logic.

    def resolve_context(user_id: UUID, entity_id: UUID | None = None,
                        branch_id: UUID | None = None,
                        group_id: UUID | None = None) -> AppContext:
        """Resolve context from user access + requested entity/branch/group."""
        # Validasi: user punya akses ke entity/branch/group yang diminta
        # Jika tidak, raise ValueError
        ...

### Context Switching API

    def switch_to_entity(entity_id: UUID) -> None:
        """Switch active context to an entity (company-level)."""
        ...

    def switch_to_branch(entity_id: UUID, branch_id: UUID) -> None:
        """Switch active context to a branch (operational)."""
        ...

    def switch_to_group(group_id: UUID) -> None:
        """Switch active context to a group (consolidation, read-only)."""
        ...

## Aturan

1. **Context wajib di-resolve** sebelum query operasional.
2. **`company_id` / `entity_id` dilarang** dari request body — wajib dari context.
3. **Query operasional wajib** terfilter `scope.apply(query, Model)`.
4. **Group mode = read-only** — tidak boleh create/update/delete.
5. **Context switching** harus dicatat di audit log (siapa, kapan, dari mana ke mana).
6. **User tanpa akses** ke entity/branch/group → `ValueError`.
7. **Context hilang** (None) → `RuntimeError` — jangan fallback ke unrestricted.

## Contoh Alur

### Login → Set Context

    def on_login_success(user_id: UUID) -> None:
        # Resolve default context (entity pertama yang diakses)
        entity_id = get_first_accessible_entity(user_id)
        context = resolve_context(user_id, entity_id=entity_id)
        context_manager.set(context)
        app_main_coordinator.refresh_menu()

### Switch Context

    def on_switch_entity(entity_id: UUID) -> None:
        user_id = context_manager.get().user_id
        context = resolve_context(user_id, entity_id=entity_id)
        context_manager.set(context)
        app_main_coordinator.refresh_all_modules()

### Query dengan Scope

    def _load_invoices(self, session: Session) -> list[InvoiceSnapshot]:
        context = context_manager.get()
        query = session.query(SalesInvoice).order_by(SalesInvoice.date.desc())
        scope = context.to_scope()
        if scope is not None:
            query = scope.apply(query, SalesInvoice)
        return [InvoiceSnapshot.from_model(i) for i in query.all()]

## Testing

Test wajib mencakup:
- Context tidak di-set → `RuntimeError`.
- User tanpa akses → `ValueError`.
- Switch entity → query terfilter entity baru.
- Group mode → create/update ditolak.
- Context switching tercatat di audit log.

## Referensi

- `10-architecture.md` — arsitektur umum.
- `20-database.md` — `AccessScope` dan scoping.
- `31-context-switcher-ui.md` — UI context switcher.
- `23-period-closing.md` — closing per entitas & per grup.