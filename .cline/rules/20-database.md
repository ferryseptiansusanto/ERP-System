---
disabled: true
---
# 20 — Database: SQLAlchemy 2.0, Sessions, Scoping, and Alembic

## Locked technical decisions

| Question | Answer |
| --- | --- |
| Version | **SQLAlchemy 2.0+** |
| Mapping style | **Declarative 2.0** — `Mapped[...]` + `mapped_column()` |
| Session | **Synchronous** `Session` |
| Database | **PostgreSQL** |
| Driver | **`psycopg` (v3, sync)** — DSN `postgresql+psycopg://...` |
| Migrations | **Alembic** (`alembic.ini` + `alembic/env.py`) |

Rejected and forbidden: 1.4-style `Column(Integer, ...)`,
imperative `Table(...)` + `mapper()`, `AsyncSession`,
`create_async_engine`, `psycopg2`, `asyncpg`, `aiomysql`, `aiosqlite`.
Mapping file layout is governed by `15-model-layout.md`.

## Non-negotiable facts

- There is no custom Eloquent-style ORM. Never emit `Model.create()`,
  `Model.find()`, `DB.transaction()`, `fillable`, `has_many()`,
  `.with_relations()`, or `libs/custom_orm` imports — none of them exist.
- Only `core/database.py` may construct a session. Modules must import
  `get_db_session`, never `SessionLocal`.

## Session usage

```python
from sqlalchemy.orm import Session
from core.database import get_db_session

with get_db_session() as session:
    products = session.query(Product).order_by(Product.name).all()
```

`get_db_session()` behaviour ([core/database.py](../../core/database.py)):

- yields a `Session` from `SessionLocal`
- commits **only** when `session.new`, `session.dirty`, or `session.deleted` is
  non-empty — reads cost no extra round-trip
- rolls back and re-raises on any exception
- always closes

Consequences:

- Never call `session.commit()`, `session.rollback()`, or `session.close()` in
  module code.
- Do not leave a `get_db_session()` block open across UI callbacks or store the
  `session` on `self`. One action = one short-lived session.
- Objects returned from a closed session are detached (`expire_on_commit=False`).
  Convert them to plain dataclasses/snapshots before leaving the block if the
  view needs them.

## Model conventions

File layout is defined in `15-model-layout.md`. Per class:

- `Base(DeclarativeBase)` from `model.base` is the declarative root.
- Business entities normally inherit `class X(AuditMixin, Base)`; auth tables
  that manage their own timestamps inherit `Base` directly.
- Operational documents additionally inherit `BranchScopedMixin`, which adds
  `company_id` / `branch_id` plus the composite FK
  `(branch_id, company_id) -> branches(id, company_id)`.
- Declare columns in modern style with explicit types:

```python
class Product(AuditMixin, Base):
    __tablename__ = "products"

    sku: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    sale_price: Mapped[Decimal] = mapped_column(
        Numeric(18, 4), default=Decimal("0.0000"), nullable=False
    )
```

- Reuse the enums from `model.base` (`DocumentStatus`, `AccountType`,
  `StockMoveType`, `InvoiceType`, `PermissionEffect`) instead of new string
  literals or duplicated enums.
- Declare relationships on both sides and use `back_populates`; type them as
  `Mapped["Other"]` with `from __future__ import annotations`.
- Do not change a model without also generating an Alembic revision.

## Numeric precision

- Money, tax, quantities, and ledger amounts: `Numeric(18, 4)` in the database,
  `Decimal` in Python. Exchange rates use `Numeric(18, 6)`.
- **`float` is forbidden** for any financial or stock value, including
  intermediate calculations.
- Parse user input into `Decimal` at the logic boundary
  (`Decimal(value.replace(",", ""))`) and catch `InvalidOperation` /
  `ValueError`, converting them to `ValueError` with a user-facing message.

## Query conventions

Two query styles exist in SQLAlchemy 2.0. Both are valid here:

| Situation | Style |
| --- | --- |
| New file / new function | **`select()`** with `session.execute()` / `session.scalars()` |
| Editing an existing `*_logic.py` that already uses `session.query()` | Keep `session.query()` in that file — do not mix styles in one module |

```python
from sqlalchemy import select
from sqlalchemy.orm import joinedload

stmt = (
    select(Product)
    .options(joinedload(Product.category), joinedload(Product.uom))
    .order_by(Product.name)
)
products = session.scalars(stmt).all()
```

```python
query = (
    session.query(Product)
    .options(joinedload(Product.category), joinedload(Product.uom))
    .order_by(Product.name)
)
```

- Use `session.get(Model, pk)` for a primary-key lookup; it returns `None` when
  missing. Raise `ValueError` in the logic layer, not `HTTPException`.
- Use `joinedload` / `selectinload` for relationships that the view renders, to
  avoid N+1 queries.
- Use `func.sum(...)` and `func.count(...)` for aggregates instead of loading
  rows into Python.
- Search filters use `ilike` with a `%term%` pattern; strip the term first and
  keep it parameterized (never build SQL text by concatenation).

## Company / branch scoping

Every operational query must be scoped. Configuration comes from
`AccessScope` ([core/access_scope.py](../../core/access_scope.py)):

```python
query = session.query(StockMove).options(joinedload(StockMove.warehouse))
if scope is not None:
    query = scope.apply(query, StockMove)          # company + branch rows
```

| Method | Use for |
| --- | --- |
| `scope.apply(query, Model)` | Operational documents (branch-scoped) |
| `scope.apply_with_shared(query, Model)` | Master data with company-less template rows (e.g. chart of accounts) |
| `scope.stamp()` | Dict of `company_id`/`branch_id` for new operational rows |
| `scope.stamp_company()` | Dict of `company_id` for company-level master data |
| `scope.require_branch(action)` | Raise before writing from a consolidated view |
| `scope.require_company(action)` | Raise before writing company-level data |

Rules:

- Apply `scope.apply(...)` **after** `.join()` and before `.all()`.
- Stamp new rows with `**scope.stamp()` (or `stamp_company()`), never a
  hardcoded id.
- Call `scope.require_branch()` before creating a document; a document written
  from a consolidated view is invisible to every branch.
- `AccessScope` is opt-in: `None` keeps legacy unrestricted behaviour. Do not
  rely on that in application code paths — always pass the real scope.
- `scope_from_location(location)` converts the active header location into a
  scope without importing the UI layer.

## Context switching

The active entity, branch, and group context is resolved from
`core/context.py`:

```python
from core.context import context_manager

context = context_manager.get()
scope = context.to_scope()
query = scope.apply(query, Model) if scope is not None else query
```

- Never accept `company_id` / `entity_id` from a request body; get it from
  context.
- Group mode (`context.is_group_mode()`) is read-only.
- Record context switches in the audit log.
- See `11-context-switching.md` for the full context contract.

## Multi-currency

- Each entity has a functional `base_currency`; each group has a
  `reporting_currency`.
- Record transaction currency and amount, plus the amount converted to the
  entity's base currency.
- Translate balances to the group's reporting currency during consolidation.
- Use closing rates for the balance sheet, average rates for profit and loss,
  and historical rates for equity.
- Record translation differences in a separate equity reserve, not profit and
  loss. See `21-multi-currency.md`.

## Intercompany

- Mark every intercompany transaction and record both
  `from_entity_id` and `to_entity_id`.
- Reconcile balances and transactions before consolidation; block consolidation
  when there is an unresolved difference.
- Eliminate reconciled intercompany balances and transactions during
  consolidation. See `22-intercompany.md`.

## Period closing

- Support entity-level and group-level closing.
- A group cannot close until all member entities are closed for the period.
- Save ownership and balance snapshots when closing a group.
- Do not reopen closed or locked periods for corrections; use a subsequent
  adjustment with an audit trail. See `23-period-closing.md`.

## Ownership and consolidation

- Keep direct, effective, and control ownership distinct.
- Base consolidation on control (`has_control`), not only on a percentage
  threshold.
- Calculate NCI when effective ownership is below 100%.
- Keep goodwill at the consolidation level.
- Detect cycles and aggregate all valid ownership paths. See
  `24-ownership-consolidation.md`.

## Raw SQL

- `session.query()` / `select()` are mandatory. Do not use `text()` with
  string-formatted SQL, `engine.execute()`, or cursor APIs.
- Read-only reporting that genuinely needs SQL must use bound parameters via
  `text("... :param").bindparams(param=value)` and live in a `*_service.py`.

## Permissions

- Logic classes set `module_id` and use `self.can(action)` / `self._require(action)`.
- `core/module_catalog.py` is the single source of truth for module ids and
  actions. Adding a module means adding a `ModulePermissionSpec` there.
- Resolve permissions against the active entity / branch / group context.
- Resolusi izin ber-DB ada di `modules/identity/identity_service.py`, bukan di
  `core/`; `core/permissions.py` hanya berisi `DENY_PRECEDENCE`,
  `EffectivePermissions`, dan `combine_permissions`.

## Alembic workflow

Schema changes are applied only through migrations:

```bash
uv run alembic revision --autogenerate -m "add_product_barcode"
```

- Review every generated revision before applying it: autogenerate misses
  `ondelete`, partial indexes, and server defaults.
- One logical change per revision; give it a descriptive `snake_case` message.
- Existing revisions under `alembic/versions/` are immutable — fix forward with
  a new revision instead of editing history that may already be applied.
- Never call `Base.metadata.create_all()` from application code.
- Apply a reviewed migration only when explicitly requested and the target
  database is confirmed. Never apply it to a user or production database
  otherwise.
- For the detailed generation and review procedure, use
  [`buat-migrasi`](../skills/buat-migrasi/SKILL.md).

## Testing

- Add tests for every new model, query, and migration.
- Cover happy paths, edge cases, and expected failures.
- Migration tests should verify both upgrade and downgrade against a test
  database. See `41-testing.md`.
