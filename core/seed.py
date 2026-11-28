from __future__ import annotations

from typing import Tuple

from sqlalchemy.orm import Session

from model.models import Role

# Default roles mirror the legacy example ("Admin", "Kasir", "Manager").
DEFAULT_ROLES: Tuple[Tuple[str, str], ...] = (
    ("admin", "Admin"),
    ("kasir", "Kasir"),
    ("manager", "Manager"),
)


def seed_default_roles(session: Session) -> None:
    """Insert the default roles when the roles table is still empty."""
    if session.query(Role).count() > 0:
        return
    for code, name in DEFAULT_ROLES:
        session.add(Role(code=code, name=name))
    session.flush()
