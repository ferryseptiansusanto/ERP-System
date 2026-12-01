# Workflow — Database Migration (Alembic)

Configuration facts for this repo:

- `alembic.ini` keeps a placeholder `sqlalchemy.url`; `alembic/env.py` overrides
  it with `DATABASE_URL` from `.env`. Never commit a real URL into `alembic.ini`.
- `env.py` adds the project root to `sys.path` and sets
  `target_metadata = Base.metadata`. `Base` must come from the `model` package
  barrel so every split domain module is imported — otherwise autogenerate
  silently misses the tables it never imported.
- Existing revisions in `alembic/versions/` are history. Do not rewrite a
  revision that may already be applied.

## Steps

1. **Edit the model** in the owning file under `model/` (columns, constraints,
   relationships, indexes), and re-export new classes from `model/__init__.py`.

2. **Autogenerate** a revision:

   ```bash
   uv run alembic revision --autogenerate -m "add_product_barcode"
   ```

   Use a descriptive `snake_case` message; one logical change per revision.

3. **Review the generated file** in `alembic/versions/`. Autogenerate is a draft,
   not a result. Check specifically:
   - `ondelete=` behaviour on new foreign keys.
   - `server_default` for non-nullable columns added to populated tables.
   - Partial/unique indexes and `UniqueConstraint` names.
   - Enum type creation for new `enum.Enum` classes.
   - `downgrade()` actually reverses `upgrade()`.
   - No unrelated drop/create churn caused by metadata drift.

4. **Apply**:

   ```bash
   uv run alembic upgrade head
   ```

5. **Verify** the schema matches: re-run
   `uv run alembic revision --autogenerate -m "check"` and confirm the generated
   file is empty, then delete it.

## Data migrations

When a column becomes non-nullable or is renamed:

1. Add the nullable column / new name in one revision.
2. Backfill with an `op.execute(...)` using bound parameters, batched for large
   tables.
3. Enforce `nullable=False` or drop the old column in a later revision.

Do not combine destructive changes with backfills in a single revision when the
table is large.

## Rollback

```bash
uv run alembic downgrade -1
```

`downgrade()` must be written and tested for every revision, especially before a
release.

## Prohibitions

- No `Base.metadata.create_all()` in application code.
- No manual `ALTER TABLE` against production; every change is a revision.
- No editing of `alembic/versions/0001_baseline.py` (or any committed revision).
