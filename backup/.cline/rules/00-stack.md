# 00 — Stack, Environment, and Project Map

## Identity

Desktop ERP for mid-market companies. UI is Flet, persistence is PostgreSQL via
SQLAlchemy 2.x declarative models, migrations are Alembic. There is **no custom
ORM** in this repository: `libs/` is empty, and every database access goes
through SQLAlchemy.

## Runtime and dependencies

| Component | Version / Note |
| --- | --- |
| Python | `>=3.12` (`.python-version`) |
| Flet | `>=1.1.4` — Flet 1.x API only, see `30-flet-ui.md` |
| SQLAlchemy | `>=2.1.9` — `DeclarativeBase` + `Mapped` / `mapped_column` |
| Driver | `psycopg[binary]` — **synchronous** driver |
| Migrations | Alembic (`alembic.ini`, `alembic/env.py`) |
| Validation | Pydantic v2 |
| Auth | `passlib` / `bcrypt` |
| Documents | `weasyprint`, `openpyxl` |

Never introduce an async database driver, `create_async_engine`, or
`AsyncSession`. The whole persistence layer is synchronous by design.

## Commands

Always use `uv`. Do not suggest `pip install` or manual venv activation.

```bash
uv run main.py                 # run the desktop app
uv add <package>               # add a dependency
uv run alembic upgrade head    # apply migrations
```

## Configuration

`DATABASE_URL` is mandatory and read from `.env` (git-ignored). `.env.example`
documents the expected shape:

```dotenv
DATABASE_URL=postgresql+psycopg://user:password@host:5432/erp_db
```

`core/database.py` raises `RuntimeError` when it is missing. Never hardcode
credentials, and never print or log `DATABASE_URL`.

Optional: `DB_POOL_PRE_PING=true` re-enables the per-checkout ping. It is off by
default because remote latency makes it expensive.

## Project map — single source of truth

| Path | Responsibility |
| --- | --- |
| `main.py` | Entry point, must stay tiny; `ft.run(main)` |
| `core/database.py` | `engine`, `SessionLocal`, `get_db_session()`, `warm_up_database()` |
| `core/base_logic.py` | `BaseLogic`: permission helpers + `set_field` |
| `core/base_module.py` | `BaseModule` ABC: `module_id`, `title`, `icon`, `get_main_view()` |
| `core/access_scope.py` | `AccessScope`: company/branch filtering + stamping |
| `core/permissions.py` | `EffectivePermissions.allows_action(module_id, action)` |
| `core/module_catalog.py` | `MODULES` / `MODULE_BY_ID`: permission catalog per module |
| `core/theme.py` | Colors, typography, spacing constants |
| `model/` | Declarative models — today a single `models.py`, target is one file per domain (`base`, `auth`, `access`, `company`, `master_data`, `inventory`, `purchasing`, `sales`, `accounting`); see `15-model-layout.md` |
| `modules/<feature>/` | Feature module: `_state`, `_logic`, `_view`, `_coordinator` |
| `modules/app_main/` | Shell: sidebar, topbar, navigation, workspace |
| `components/` | Reserved for reusable Flet controls; currently empty |
| `libs/` | Empty — there is no custom ORM vendored here |
| `alembic/versions/` | Migration history |

Schema changes belong in the owning `model/` domain file **and** a new Alembic
revision. Never create tables ad hoc from application code.
