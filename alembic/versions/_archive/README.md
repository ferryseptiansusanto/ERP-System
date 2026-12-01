# Archived revisions — not part of the migration history

These files are the original incremental chain:

```
0fef682f46ab (initial_erp_tables)
  -> bb72c5290238 (inventory_tables)
  -> 9c51c3472398 (purchasing_tables)
  -> ad3c630f2d37 (sales_tables)
  -> b8ad897aea84 (accounting_tables)
  -> b2d5a71f9c38 (branch_and_access_tables)
  -> a6c21e90bd34 (user_scope_assignments)
  -> c4f7b21d8e05 (scoped_company_id)
```

`0001_baseline` squashes that chain into one revision generated directly from
the models (`down_revision = None`). Keeping both graphs side by side produced
two Alembic heads, and a database can never be "up to date" for two heads, so
`alembic revision --autogenerate` failed with:

    Target database is not up to date.

The chain is kept for reference only. Alembic ignores this folder because
`alembic.ini` does not enable `recursive_version_locations`, so only `*.py`
directly inside `alembic/versions/` is loaded.

They are not deleted because a database created before the squash may still
carry one of these ids in `alembic_version`; that row is moved to
`0001_baseline` with `alembic stamp --purge 0001_baseline` (no DDL is executed,
`--purge` first clears every row of `alembic_version`).

Procedure used, kept here for the record:

1. Move the eight legacy files into this folder so only `0001_baseline` remains
   a head (`alembic heads` reports exactly one revision).
2. Restore them temporarily, run `alembic stamp --purge 0001_baseline`, archive
   them again. `stamp` needs the old id on disk once to resolve the row it is
   replacing; with a single stacked row the plain `stamp` would leave the old
   row behind because the version table is keyed per revision.
3. Verify with `alembic current` (`0001_baseline (head)`), `alembic heads`
   (one head), and `alembic check` ("No new upgrade operations detected").
