---
disabled: true
---
# 40 — Code Style and Error Handling

## Language

- Comments, docstrings, log messages: **English**.
- User-facing UI strings and messages stored in `state.error_message` /
  `state.success_message`: **Indonesian**.
- Identifier names: English, `snake_case` for functions/variables/modules,
  `PascalCase` for classes, `UPPER_CASE` for constants.

## Formatting

- PEP 8; 4-space indentation; keep lines at or under 88 characters.
- Two blank lines between top-level definitions, one between methods.
- Imports grouped standard library / third-party / first-party, separated by a
  blank line. Prefer absolute imports of first-party packages
  (`from core.database import get_db_session`).
- Add `from __future__ import annotations` to modules that use modern type
  syntax or forward references, matching neighbouring files.
- No wildcard imports (`from module import *`). The single exception is the
  `model/models.py` compatibility façade described in `15-model-layout.md`,
  which re-exports the `model` package with an explicit `# noqa: F401,F403`.

## Type hints are mandatory

Every function and method declares parameter and return types. Use
`Optional[...]`/`| None` for nullable values, `Sequence`/`List` for collections,
and `Callable[[], None]` for callbacks.

```python
def get_on_hand(
    session: Session,
    product_id: UUID,
    warehouse_id: Optional[UUID] = None,
    scope: Optional[AccessScope] = None,
) -> Decimal:
```

Avoid `Any` unless the value really is unconstrained (e.g. `BaseLogic.state`
holds a heterogeneous state dataclass).

## Docstrings

Write a one-line summary in the imperative mood, then detail only when the
contract is non-obvious (commit semantics, scoping, or side effects). Document
raised exceptions when callers must handle them.

## Logging

- Use `logging.getLogger(__name__)` at module level; never `print()`.
- `logger.exception(...)` inside `except` blocks that swallow the error after
  converting it into a user message.
- `logger.warning(...)` for rejected user input and integrity conflicts.
- Never log `DATABASE_URL`, passwords, tokens, or full row dumps.

## Exceptions

- No bare `except:`. Catch the narrowest type that you can actually handle.
- `ValueError` is the contract for user-facing, expected failures ("SKU sudah
  digunakan", "Produk tidak ditemukan"). The `_mutate` wrapper converts it into
  `state.error_message`.
- `IntegrityError` (SQLAlchemy) is caught at the mutation boundary and reported
  as a duplicate/constraint problem.
- Anything else is unexpected: log with `logger.exception` and show a generic
  Indonesian message. Do not leak stack traces or SQL to the UI.
- Never swallow an exception silently (`except SomeError: pass`) without a
  comment explaining why it is safe.

## Validation at the boundary

- Trim text inputs and validate required fields inside the logic layer before
  touching the session.
- Parse decimals and dates in the logic layer, not in the view:
  `parse_decimal(value, "Harga jual")`, `parse_date(value)`.
- Reject operations with permission checks first:
  `self._require("update")` before mutating.

## Structure

- Keep one responsibility per file; split rather than grow a module past a few
  hundred lines.
- Prefer importing an existing helper (`modules/<domain>/<domain>_service.py`,
  `core/access_scope.py`) over duplicating a query.
- No circular imports: `core` must not import from `modules`.
- Keep `main.py` under ~15 lines.
- Do not add dependencies for something the standard library or an existing
  dependency already provides.
