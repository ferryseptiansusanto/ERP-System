"""Integration-test fixtures: one disposable PostgreSQL database per session.

``tests/unit`` never opens a connection; anything that needs real rows lives
here (``tests/conftest.py``). The database is derived from ``DATABASE_URL`` by
appending ``_test`` to its name, rebuilt from the Alembic migrations, and dropped
again at the end of the session — a developer's own data is never touched. When
the server cannot be reached the tests skip instead of failing.
"""

from __future__ import annotations

import os
import socket
import sys
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

import pytest

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

#: Suffix appended to the configured database name.
TEST_DB_SUFFIX = "_test"


def _urls():
    """Return ``(maintenance_url, test_url)`` derived from ``DATABASE_URL``."""
    from sqlalchemy.engine import make_url

    from core.database import DATABASE_URL

    base = make_url(DATABASE_URL)
    test_url = base.set(database=f"{base.database}{TEST_DB_SUFFIX}")
    return base.set(database="postgres"), test_url


def _ensure_reachable(url) -> None:
    """Skip quickly when the PostgreSQL host is offline.

    ``psycopg`` can wait for the OS connect timeout on an unreachable LAN host,
    which makes pytest look hung. A short TCP probe turns that into a normal
    ``skip`` before any SQLAlchemy connection is attempted.
    """
    host = url.host or "localhost"
    port = url.port or 5432
    try:
        with socket.create_connection((host, port), timeout=3):
            return
    except OSError as exc:
        pytest.skip(f"database uji tidak tersedia: {host}:{port} ({exc})")


@pytest.fixture(scope="session")
def test_database() -> Iterator["object"]:
    """Create the test database, migrate it, and drop it afterwards."""
    from alembic import command
    from alembic.config import Config
    from sqlalchemy import create_engine, text

    maintenance_url, test_url = _urls()
    _ensure_reachable(maintenance_url)
    maintenance = create_engine(
        maintenance_url,
        isolation_level="AUTOCOMMIT",
        connect_args={"connect_timeout": 5},
    )
    try:
        with maintenance.connect() as conn:
            conn.execute(text(f'DROP DATABASE IF EXISTS "{test_url.database}" WITH (FORCE)'))
            conn.execute(text(f'CREATE DATABASE "{test_url.database}"'))
    except Exception as exc:  # noqa: BLE001 - any connection problem means skip
        maintenance.dispose()
        pytest.skip(f"database uji tidak tersedia: {exc}")
    maintenance.dispose()

    test_dsn = test_url.render_as_string(hide_password=False)
    previous = os.environ.get("DATABASE_URL")
    os.environ["DATABASE_URL"] = test_dsn

    engine = None
    try:
        command.upgrade(Config(str(ROOT / "alembic.ini")), "head")
        engine = create_engine(test_dsn)
        yield engine
    finally:
        if engine is not None:
            engine.dispose()
        if previous is None:
            os.environ.pop("DATABASE_URL", None)
        else:
            os.environ["DATABASE_URL"] = previous
        try:
            maintenance = create_engine(
                maintenance_url,
                isolation_level="AUTOCOMMIT",
                connect_args={"connect_timeout": 5},
            )
            with maintenance.connect() as conn:
                conn.execute(
                    text(
                        f'DROP DATABASE IF EXISTS "{test_url.database}" '
                        "WITH (FORCE)"
                    )
                )
            maintenance.dispose()
        except Exception:  # noqa: BLE001 - the server may still be unavailable
            pass


@pytest.fixture
def db_session(test_database) -> Iterator[tuple]:
    """Yield ``(session, factory)`` bound to a transaction that is rolled back.

    Every test therefore starts from the migrated schema with no rows, and the
    database is left exactly as the previous test found it. Sessions join the
    outer transaction through a SAVEPOINT, so a rollback inside the logic layer
    cannot discard the transaction the fixture owns.
    """
    from sqlalchemy.orm import sessionmaker

    connection = test_database.connect()
    transaction = connection.begin()
    factory = sessionmaker(
        bind=connection,
        autoflush=False,
        expire_on_commit=False,
        join_transaction_mode="create_savepoint",
    )
    session = factory()
    try:
        yield session, factory
    finally:
        session.close()
        transaction.rollback()
        connection.close()


@contextmanager
def session_scope(factory) -> Iterator["object"]:
    """Stand-in for ``core.database.get_db_session`` used by the logic layer.

    It mirrors the production contract exactly: commit only when something
    changed, roll back and re-raise on any exception, always close. Because the
    session joins the outer test transaction through a SAVEPOINT, ``commit``
    releases that savepoint while the fixture still rolls the whole thing back
    at the end — and a rejected operation leaves no row behind, which is what
    ``_mutate`` relies on.
    """
    session = factory()
    try:
        yield session
        if session.new or session.dirty or session.deleted:
            session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()




@pytest.fixture
def session_scope_factory():
    """Expose :func:`session_scope` so a test can patch a module's session."""
    return session_scope


@pytest.fixture
def patched_logic(db_session, monkeypatch):
    """Return ``(logic, session, factory)`` wired to the test transaction.

    The logic layer normally opens its own sessions through
    ``core.database.get_db_session``; here that factory is replaced so every
    write lands in the transaction this fixture rolls back. Nothing can leak
    into the developer's database even if a test forgets an assertion.
    """
    from modules.group import group_logic
    from modules.group.group_logic import GroupLogic
    from modules.group.group_state import GroupState

    session, factory = db_session
    monkeypatch.setattr(
        group_logic, "get_db_session", lambda: session_scope(factory)
    )
    logic = GroupLogic(state=GroupState(), on_change=lambda: None)
    return logic, session, factory


@pytest.fixture
def patched_intercompany_logic(db_session, monkeypatch):
    """Return ``(logic, session, factory)`` for the intercompany module.

    Same contract as :func:`patched_logic`: the module-level
    ``get_db_session`` is replaced with the test transaction, so an elimination
    is committed only inside the savepoint the fixture rolls back.
    """
    from modules.intercompany import intercompany_logic
    from modules.intercompany.intercompany_logic import IntercompanyLogic
    from modules.intercompany.intercompany_state import IntercompanyState

    session, factory = db_session
    monkeypatch.setattr(
        intercompany_logic, "get_db_session", lambda: session_scope(factory)
    )
    logic = IntercompanyLogic(state=IntercompanyState(), on_change=lambda: None)
    return logic, session, factory


@pytest.fixture
def patched_invoice_logic(db_session, monkeypatch):
    """Return ``(logic, session, factory)`` for the customer-invoice module.

    The caller assigns ``logic.scope`` after creating the company/branch, then
    calls ``refresh()``; the module-level ``get_db_session`` already points at
    the test transaction.
    """
    from modules.sales.invoice import invoice_logic
    from modules.sales.invoice.invoice_logic import InvoiceLogic
    from modules.sales.invoice.invoice_state import InvoiceState

    session, factory = db_session
    monkeypatch.setattr(
        invoice_logic, "get_db_session", lambda: session_scope(factory)
    )
    logic = InvoiceLogic(state=InvoiceState(), on_change=lambda: None)
    return logic, session, factory


@pytest.fixture
def patched_vendor_bill_logic(db_session, monkeypatch):
    """Return ``(logic, session, factory)`` for the vendor-bill module."""
    from modules.purchasing.vendor_bill import vendor_bill_logic
    from modules.purchasing.vendor_bill.vendor_bill_logic import VendorBillLogic
    from modules.purchasing.vendor_bill.vendor_bill_state import VendorBillState

    session, factory = db_session
    monkeypatch.setattr(
        vendor_bill_logic, "get_db_session", lambda: session_scope(factory)
    )
    logic = VendorBillLogic(state=VendorBillState(), on_change=lambda: None)
    return logic, session, factory


@pytest.fixture
def patched_journal_logic(db_session, monkeypatch):
    """Return ``(logic, session, factory)`` for the journal module.

    The caller assigns ``logic.scope`` after creating the company/branch; the
    module-level ``get_db_session`` already points at the test transaction.
    """
    from modules.accounting.journal import journal_logic
    from modules.accounting.journal.journal_logic import JournalLogic
    from modules.accounting.journal.journal_state import JournalState

    session, factory = db_session
    monkeypatch.setattr(
        journal_logic, "get_db_session", lambda: session_scope(factory)
    )
    logic = JournalLogic(state=JournalState(), on_change=lambda: None)
    return logic, session, factory



