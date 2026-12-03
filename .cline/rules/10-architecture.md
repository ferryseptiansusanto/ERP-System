# 10 — Architecture: Coordinator Pattern and Unidirectional Data Flow

## Layer model

```text
View (Flet controls)  ->  Logic (business rules + queries)  ->  State (plain dataclass)
        ^                                                              |
        +-------------------- on_change callback ----------------------+
```

`Coordinator` assembles the three parts and is the only object `app_main` sees.

Hard rules:

1. **No database access in `*_view.py` or `*_state.py`.** Ever.
2. **No Flet import in `*_state.py`.** State must stay a plain dataclass.
3. `*_logic.py` owns queries and transactions; it mutates `State` and calls
   `on_change`.
4. `*_view.py` renders from `State` and forwards user intent to `Logic`.
5. `*_coordinator.py` wires the parts and implements `BaseModule`.

## The 4-file module contract

Folder `modules/<feature>/`, files prefixed with the feature name:

| File | Class | Contract |
| --- | --- | --- |
| `<feature>_state.py` | `<Feature>State` | `@dataclass`; UI-scoped data only (`items`, `search_query`, `is_loading`, `error_message`, `success_message`) |
| `<feature>_logic.py` | `<Feature>Logic(BaseLogic)` | Public action methods, private `_load_*` / `_get_*` helpers, `_mutate()` wrapper |
| `<feature>_view.py` | `<Feature>View(ft.Container)` | Builds controls once, exposes `render()`. Use `ft.Column` / `ft.Row` when the layout is genuinely one-dimensional |
| `<feature>_coordinator.py` | `<Feature>Coordinator(BaseModule)` | Instantiates state/logic/view, implements properties |
| `<feature>_components.py` | optional | Controls used only by this module |

Naming: folders `snake_case`, classes `PascalCase`, no underscores inside the
class prefix — `ProductState`, `ProductLogic`, `ProductView`, `ProductCoordinator`.

## Coordinator template

```python
class ProductCoordinator(BaseModule):
    def __init__(self, page: ft.Page) -> None:
        self.page = page
        self.state = ProductState()
        self.logic = ProductLogic(state=self.state, on_change=self._on_state_change)
        self.view = ProductView(page=self.page, state=self.state, logic=self.logic)

    @property
    def module_id(self) -> str:
        return "master_data_product"

    @property
    def title(self) -> str:
        return "Master Product"

    @property
    def icon(self) -> ft.Icons:
        return ft.Icons.INVENTORY_2

    def get_main_view(self) -> ft.Control:
        self.logic.refresh()
        return self.view

    def _on_state_change(self) -> None:
        self.view.render()
```

## Registering a module — all three places

A new module is not finished until it is registered in:

1. `modules/app_main/app_main_coordinator.py` — add a `ModuleSpec` to a category
   (`_spec(...)` for master data/plugins, explicit `lambda` when the coordinator
   needs `scope` / `permissions`).
2. `core/module_catalog.py` — add a `ModulePermissionSpec` with the same
   `module_id`. Use `actions=READ_ONLY_ACTIONS` for reports/ledgers.
3. The logic's `module_id` attribute, so `BaseLogic.can()` resolves permissions.

`_validate_permission_catalog()` logs a warning when (1) and (2) drift apart.
Keep them identical.

## BaseLogic

`BaseLogic` provides permissions and state helpers only — **it has no CRUD
helpers**. Do not re-implement or duplicate those responsibilities.

- `module_id: str` — catalog id, e.g. `sales_invoice`.
- `self.can("create") -> bool` — branch on permissions.
- `self._require("update")` — raises `ValueError` when denied. Use `ValueError`
  (not `PermissionError`) so the existing `_mutate` wrappers surface the message.
- `self.set_field(name, value, auto_strip=False, refresh_ui=False)` — validated
  state setter that clears `error_message` automatically.

## Multi-company context

Every operational module must use the active context:

- `context.entity_id` — active legal entity (company).
- `context.branch_id` — active branch (operational unit).
- `context.group_id` — active reporting group (consolidation reports).

Context is managed by `core/context.py` and resolved into `AccessScope`.

- Scope every operational query with the active context.
- Never take `company_id` / `entity_id` from a request body; use context.
- Context switching follows `11-context-switching.md`.
- The header context switcher follows `31-context-switcher-ui.md`.

## Data access: no repository layer

This project deliberately has **no `Repository` classes**. Follow the existing
convention instead of inventing a new layer:

- **Single-module queries** live in the module's `*_logic.py` as private
  `_load_*` / `_get_*` methods that take `session: Session`.
- **Cross-module queries** live in `<domain>_service.py` as stateless
  module-level functions that receive the session:
  `get_on_hand(session, ...)`, `get_stock_totals(session, ...)`,
  `get_account_balance(session, ...)`, `load_products(session)`.
  These are query helpers, not repositories: no state, no caching, no hidden
  session.
- **Scoping** is applied with `AccessScope.apply(query, Model)` inside the same
  function.

## Transitions and mutation wrapper

All writes go through a wrapper that opens one session, maps exceptions to
user-facing messages, and refreshes the list:

```python
def _mutate(self, operation: Callable[[Session], None], success_message: str) -> None:
    self.state.error_message = ""
    self.state.success_message = ""
    try:
        with get_db_session() as session:
            operation(session)
    except ValueError as exc:
        self.state.error_message = str(exc)
    except IntegrityError:
        self.state.error_message = "Data duplikat atau melanggar aturan integritas."
    except Exception:
        logger.exception("Unexpected error during product operation")
        self.state.error_message = "Terjadi kesalahan tak terduga."
    else:
        self.state.success_message = success_message
    self.refresh()
```

Multi-table business operations that must stay atomic belong inside a single
`get_db_session()` block. Do not split one business operation across two
context managers, and do not call `session.commit()` manually — the context
manager commits once at the end and rolls back on any exception.

## Cross-module communication

Use `core/event_bus.py` for notifications between modules. Do not import another
module's `*_view.py` or `*_coordinator.py` from a logic class. Importing another
domain's `*_service.py` functions is allowed and preferred over duplicating a
query.

## Import direction

`core` <- `model` <- `modules/<feature>` <- `app_main` <- `main.py`.

Imports must flow one way. When a helper is needed by two modules, move it into
`core/` or the owning domain's `*_service.py`, never into a shared "utils"
grab-bag that imports modules back.

`core/context.py` hanya berisi `AppContext` + `ContextManager` (tanpa akses DB);
resolve/switch/audit context ada di `modules/identity/context_service.py`.

## Multi-company module pattern

For an operational module, pass `scope` and `permissions` through the
coordinator:

    class ProductCoordinator(BaseModule):
        def __init__(
            self,
            page: ft.Page,
            scope: AccessScope | None = None,
            permissions: EffectivePermissions | None = None,
        ) -> None:
            self.page = page
            self.scope = scope
            self.permissions = permissions
            self.state = ProductState()
            self.logic = ProductLogic(
                state=self.state,
                on_change=self._on_state_change,
                scope=scope,
                permissions=permissions,
            )
            self.view = ProductView(page=self.page, state=self.state, logic=self.logic)

Logic applies the scope to every operational query:

    def _load_products(self, session: Session) -> list[ProductSnapshot]:
        query = session.query(Product).order_by(Product.name)
        if self.scope is not None:
            query = self.scope.apply(query, Product)
        return [ProductSnapshot.from_model(product) for product in query.all()]

`AccessScope` remains optional for legacy callers, but application code must
always pass the correct scope.
