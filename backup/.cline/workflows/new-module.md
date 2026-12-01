# Workflow — Add a New Feature Module

Use this checklist for any new screen (master data, document, or report). Read
`../rules/10-architecture.md` and `../rules/20-database.md` first.

## 0. Inspect before writing

- Open the closest existing module in the same domain and mirror its structure.
  Master data: `modules/master_data/product/`. Document: `modules/sales/invoice/`.
  Report: `modules/accounting/general_ledger/`.
- Confirm the tables and relationships already exist under `model/`. Do not
  invent columns that are not in the schema.

## 1. Schema (only when new tables/columns are required)

1. Add or extend the model in the domain file under `model/` (see
   `../rules/15-model-layout.md`), not in a new ad-hoc file:
   - `class Thing(AuditMixin, Base)` for entities, plus `BranchScopedMixin` for
     operational records.
   - `Mapped[...]` + `mapped_column(...)`, `Numeric(18, 4)` for money/quantity.
   - Declare relationships with `back_populates` and string targets.
   - Re-export the class from `model/__init__.py`.
2. Generate and review the migration (see `new-migration.md`).

## 2. State — `modules/<feature>/<feature>_state.py`

- `@dataclass` only. No Flet import, no SQLAlchemy import.
- Fields: list of snapshots/rows, selection ids, `search_query`, `is_loading`,
  `error_message`, `success_message`, plus form fields.
- Provide lightweight `@dataclass(frozen=True)` snapshot types for rows handed to
  the view, so no detached ORM instance escapes the session.

## 3. Logic — `modules/<feature>/<feature>_logic.py`

- `class <Feature>Logic(BaseLogic)` with `module_id` set to the catalog id.
- Public actions: `refresh()`, `set_search()`, `create_*()`, `update_*()`,
  `delete_*()`, `submit()` / `post()` where applicable.
- Private data access: `_load_*()`, `_get_*()` taking `session: Session`.
- Every write goes through `_mutate(operation, success_message)`.
- Apply `scope.apply(query, Model)` on operational queries and
  `**scope.stamp()` on inserts.
- Import shared queries from `<domain>_service.py` instead of copying them.
- Wrap multi-table operations in a single `with get_db_session() as session:`.

## 4. View — `modules/<feature>/<feature>_view.py`

- `class <Feature>View(ft.Container)`; build the control tree in `__init__`
  and expose `render()` that updates it from `state`.
- No database access. Forward user intent to `logic`.
- Show `state.error_message` / `state.success_message`, and a
  `ft.ProgressRing` while `state.is_loading`.
- Use `core/theme.py` constants for colors and spacing.

## 5. Coordinator — `modules/<feature>/<feature>_coordinator.py`

- `class <Feature>Coordinator(BaseModule)` implementing `module_id`, `title`,
  `icon`, `get_main_view()`.
- Instantiate `State`, `Logic(state=..., on_change=self._on_state_change)`,
  `View(page=..., state=..., logic=...)`.
- `_on_state_change()` calls `self.view.render()`.
- Accept `scope` / `permissions` in `__init__` only when the module needs them;
  `AppMainCoordinator._spec` inspects the signature and passes only what exists.

## 6. Register — three mandatory edits

1. `modules/app_main/app_main_coordinator.py` — add the entry to the right
   category via `self._spec(module_id, title, icon, CoordinatorCls)`, or an
   explicit `ModuleSpec(... lambda: Coordinator(page=..., scope=..., permissions=...))`.
2. `core/module_catalog.py` — add a matching `ModulePermissionSpec` with the same
   `module_id`; use `actions=READ_ONLY_ACTIONS` for reports.
3. Keep `module_id` in the logic identical to both.

## 7. Verify

```bash
uv run python -c "import modules.<feature>.<feature>_coordinator"
uv run main.py
```

- Open the menu entry, exercise create/update/delete, and confirm permission
  denial still shows the Indonesian message.
- Check the console for the `_validate_permission_catalog()` warnings — they must
  not list the new module.
