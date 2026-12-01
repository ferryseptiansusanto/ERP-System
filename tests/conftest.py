"""Shared pytest configuration.

These are pure unit tests: they never open a database connection, so they run
in CI without a PostgreSQL instance. Anything that needs real rows belongs in
``tests/integration`` with a dedicated test database.
"""

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.context import context_manager  # noqa: E402


@pytest.fixture(autouse=True)
def reset_context():
    """Every test starts and finishes without an active context."""
    context_manager.clear()
    yield
    context_manager.clear()
