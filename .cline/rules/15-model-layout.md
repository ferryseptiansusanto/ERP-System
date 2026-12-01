---
disabled: true
---
# 15 — Model Layout: One File per Domain

This rule fixes the **SQLAlchemy mapping style** and the **target file layout** of
the `model/` package. It applies to every new or touched table.

## Decisions (locked)

| Question | Decision |
| --- | --- |
| SQLAlchemy version | **2.0+** |
| Mapping style | **A — Declarative 2.0**: `Mapped[...]` + `mapped_column()` |
| 1.4 `Column(Integer, ...)` style | **Forbidden** in new code |
| Imperative mapping (`Table` + `mapper()`) | **Forbidden** |
| Session | **Synchronous** `Session` — no `AsyncSession` |
| Driver | **PostgreSQL** via **`psycopg` (v3, sync)** |
| Migration tool | **Alembic** |

Consequences: `postgresql+psycopg://` DSNs only. `psycopg2`, `asyncpg`,
`aiomysql`, and `aiosqlite` are not used. Do not add an async engine.

## Current state vs target state

Today all tables live in a single `model/models.py` (~1.2k lines, 30+ tables).

The target is **one file per domain**:

```text
model/
├── __init__.py          # barrel: re-exports every class + __all__
├── models.py            # compatibility façade during migration (< 40 lines)
├── base.py              # Base, AuditMixin, BranchScopedMixin, ALL enums
├── auth.py              # Role, Permission, RolePermission, User,
│                        #   DocumentSequence, AuditLog
├── access.py            # UserCompanyAccess, UserBranchAccess, UserAssignment,
│                        #   UserAssignmentBranch, UserAssignmentRole,
│                        #   UserPermissionOverride
├── company.py           # Company, Branch
├── group.py             # ReportingGroup, Shareholder, Ownership, GroupMembership
├── master_data.py       # Warehouse, Partner, UnitOfMeasure,
│                        #   ProductCategory, Product
├── inventory.py         # StockMove, StockMoveLine, StockOpname, StockOpnameLine
├── purchasing.py        # PurchaseRequest/Order/GoodsReceipt/VendorBill + lines
├── sales.py             # Quotation/SalesOrder/DeliveryOrder/CustomerInvoice + lines
├── accounting.py        # ChartOfAccounts, JournalEntry, JournalEntryLine
├── intercompany.py      # IntercompanyAccount, IntercompanyTransaction
├── consolidation.py     # PeriodClosing, ConsolidationSnapshot, ExchangeRate,
│                        #   Acquisition, Goodwill, NciCalculation
└── context.py           # UserContextPreference
```

File names follow the domain, **not** the table. `partner.py` + `product.py` +
`warehouse.py` would be wrong: they belong to `master_data.py`.

When a new table is introduced, place it in the file whose domain matches the
module id in `core/module_catalog.py` (e.g. `sales_invoice` -> `model/sales.py`).
Create a new file only when a genuinely new domain appears.

## Mandatory pieces

### `model/base.py` holds every shared primitive

`Base`, `AuditMixin`, `BranchScopedMixin`, and **all** `enum.Enum` classes
(`DocumentStatus`, `AccountType`, `StockMoveType`, `InvoiceType`,
`PermissionEffect`, `LegalForm`, `GroupType`, `ClosingStatus`,
`TranslationType`). No other file may declare an enum that a second file
needs, and no other file may define a `Base` or a second mixin set.

### `model/__init__.py` is a complete barrel

It must import **every** model module and re-export the public classes:

```python
from model.base import AuditMixin, Base, BranchScopedMixin, DocumentStatus
from model.company import Branch, Company
from model.group import GroupMembership, Ownership, ReportingGroup, Shareholder
# ... every domain module ...

__all__ = ["Base", "Branch", "Company", "DocumentStatus", "..."]
```

Why: `Base.metadata` is only complete after every mapped class is imported.
Alembic autogenerate and `--autogenerate` diffing silently miss tables that
were never imported, which produces empty or destructive revisions.

### `alembic/env.py` imports the package, not one file

```python
from model import Base

target_metadata = Base.metadata
```

Importing the barrel guarantees all split modules are registered.

### `model/models.py` becomes a thin compatibility façade

During the split, existing call sites (`from model.models import Product`) must
keep working. Keep `models.py` as a re-export shim:

```python
"""Backward-compatible façade. Import from ``model`` instead."""
from model import *  # noqa: F401,F403
from model import __all__  # noqa: F401
```

New code imports from the package or the domain module:

```python
from model import Product
from model.sales import SalesOrder
```

## Splitting rules

1. **Never define the same table twice.** A class moves, it does not copy. Two
   mapped classes with the same `__tablename__` in one registry raise
   `InvalidRequestError`.
2. **Split incrementally, per domain.** Move one domain at a time (base +
   enums first, then auth/access, company/group, master data, documents, then
   intercompany/consolidation). Run the app and check Alembic metadata between
   steps; an empty generated revision proves that nothing changed.
3. **Do not split while implementing an unrelated feature.** Do it as its own
   change so a schema regression is easy to attribute.
4. **Cross-file relationships use strings.** Keep
   `from __future__ import annotations` and target strings
   (`relationship(back_populates="company")` typed as `Mapped["Company"]`).
   Files then never import each other, which removes circular imports.
5. **`TYPE_CHECKING` imports only for typing.** If a real import is needed for
   anything other than annotations, the domain boundary is wrong — reconsider
   the layout.
6. **No behaviour change.** The split must produce byte-identical DDL. Verify
   with a clean `--autogenerate` run producing zero operations.

## Verification checklist after any model move

```bash
uv run python -c "from model import Base; print(len(Base.metadata.tables))"
uv run alembic revision --autogenerate -m "verify_no_changes"
uv run pytest
```

- The table count must not change.
- The generated revision must be empty; delete it.
- Test upgrades and downgrades against a disposable test database. Do not apply
  migrations to a user or production database without an explicit request.
- `uv run main.py` must start and every module must still open.

## Domain mapping — table to file

| Domain | File | Representative tables |
| --- | --- | --- |
| Base | `base.py` | `Base`, mixins, shared enums |
| Auth | `auth.py` | `roles`, `permissions`, `users`, `audit_logs` |
| Access | `access.py` | user-company, user-branch, assignment, and override tables |
| Company | `company.py` | `companies`, `branches` |
| Group | `group.py` | `reporting_groups`, `shareholders`, `ownerships`, `group_memberships` |
| Master data | `master_data.py` | `warehouses`, `partners`, `products` |
| Inventory | `inventory.py` | `stock_moves`, `stock_opnames`, and lines |
| Purchasing | `purchasing.py` | purchase requests/orders, receipts, vendor bills |
| Sales | `sales.py` | quotations, orders, delivery orders, customer invoices |
| Accounting | `accounting.py` | chart of accounts, journal entries |
| Intercompany | `intercompany.py` | intercompany accounts and transactions |
| Consolidation | `consolidation.py` | closings, snapshots, rates, acquisitions, goodwill, NCI |
| Context | `context.py` | `user_context_preferences` |
