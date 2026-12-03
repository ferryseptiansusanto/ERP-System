---
disabled: true
---
# 00 — Stack, Environment, and Project Map

## Identity

Desktop **ERP for mid-market companies with multi-company, multi-branch, and
multi-group structure**. UI is Flet, persistence is PostgreSQL via SQLAlchemy
2.x declarative models, and migrations use Alembic. The target is full PSAK 65 /
IFRS 10 consolidation support; see `01-project-goal.md` for scope. There is
**no custom ORM** in this repository: `libs/` is empty, and every database
access goes through SQLAlchemy.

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
| Testing | `pytest`, `pytest-cov`, `factory_boy` |

Never introduce an async database driver, `create_async_engine`, or
`AsyncSession`. The whole persistence layer is synchronous by design.

## Commands

Always use `uv`. Do not suggest `pip install` or manual venv activation.

```bash
uv run main.py                 # run the desktop app
uv add <package>               # add a dependency
uv run alembic revision --autogenerate -m "message"  # create migration
uv run pytest                  # run tests
uv run pytest --cov=.          # run tests with coverage
```

Apply migrations only when explicitly requested and against the confirmed target
database:

    uv run alembic upgrade head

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

## Project map — current state and target

| Path | Responsibility |
| --- | --- |
| `main.py` | Entry point, must stay tiny; `ft.run(main)` |
| `core/database.py` | `engine`, `SessionLocal`, `get_db_session()`, `warm_up_database()` |
| `core/base_logic.py` | `BaseLogic`: permission helpers + `set_field` |
| `core/base_module.py` | `BaseModule` ABC: `module_id`, `title`, `icon`, `get_main_view()` |
| `core/access_scope.py` | `AccessScope`: company/branch filtering + stamping |
| `core/context.py` | Active entity / branch / group context |
| `core/permissions.py` | `EffectivePermissions.allows_action(module_id, action)` |
| `core/module_catalog.py` | `MODULES` / `MODULE_BY_ID`: permission catalog per module |
| `core/parsing.py` | Shared input parsers: `parse_decimal`, `parse_int`, `parse_date` |
| `core/security.py` | Password hashing: `hash_password` / `verify_password` (bcrypt) |
| `core/theme.py` | Colors, typography, spacing constants |
| `core/event_bus.py` | Cross-module notifications |
| `model/` | Current: models are centralized in `model/models.py`. Target: one file per domain; see `15-model-layout.md` |
| `modules/<feature>/` | Feature module: `_state`, `_logic`, `_view`, `_coordinator` |
| `modules/app_main/` | Shell: sidebar, topbar, navigation, workspace, context switcher |
| `components/` | Reusable Flet controls; currently empty |
| `libs/` | Empty — there is no custom ORM vendored here |
| `alembic/versions/` | Migration history |
| `tests/` | Unit, integration, and end-to-end tests |

Schema changes belong in the owning `model/` domain file **and** a new Alembic
revision. Never create tables ad hoc from application code.

## Environment variables

| Variable | Required | Default | Description |
| --- | --- | --- | --- |
| `DATABASE_URL` | Yes | — | PostgreSQL DSN |
| `DB_POOL_PRE_PING` | No | `false` | Ping connections on checkout |

These are the only variables the code reads. There is deliberately no
`LOG_LEVEL` or `APP_ENV` switch: logging uses
`logging.getLogger(__name__)` per module and the application has a single run
mode, so an entry for them would document a setting nothing consumes.
