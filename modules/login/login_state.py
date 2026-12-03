from __future__ import annotations

from dataclasses import dataclass
from typing import Optional
from uuid import UUID

#: Hierarchy level used when the signed-in user has no role attached. Every
#: hierarchy check treats a higher number as the least privileged level, so an
#: unassigned user must not be mistaken for an unrestricted one.
NO_ROLE_LEVEL = 99


@dataclass(frozen=True)
class RoleSnapshot:
    """Value object with the role fields the shell and modules still read."""

    name: str
    hierarchy_level: int
    scope_type: str = "BRANCH"


@dataclass(frozen=True)
class UserSnapshot:
    """Immutable copy of the signed-in user, safe to keep outside a session.

    Built while the login session is still open
    (:func:`modules.login.login_logic.build_user_snapshot`), so no field of it
    triggers a lazy load after the session closes (``20-database.md``).
    ``role`` mirrors ``User.role`` for the callers that read it through
    ``user.__dict__``; the flat helpers below are the preferred accessors.
    """

    id: UUID
    username: str
    full_name: str
    role_id: Optional[UUID] = None
    role: Optional[RoleSnapshot] = None
    is_superadmin: bool = False
    is_superuser: bool = False

    @property
    def display_name(self) -> str:
        """Name shown in the shell header."""
        return self.full_name or self.username

    @property
    def role_name(self) -> str:
        """Name of the attached role, or an empty string when there is none."""
        return self.role.name if self.role is not None else ""

    @property
    def role_hierarchy_level(self) -> int:
        """Hierarchy level of the attached role, ``NO_ROLE_LEVEL`` if unset."""
        return self.role.hierarchy_level if self.role is not None else NO_ROLE_LEVEL


@dataclass
class LoginState:
    username: str = ""
    password: str = ""
    remember_me: bool = False
    is_loading: bool = False
    error_message: str = ""
    success_message: str = ""
    # Snapshot (not the ORM entity): the login session is closed before the
    # shell reads this value, so it must not trigger a lazy load.
    authenticated_user: Optional[UserSnapshot] = None

    @property
    def authenticated_user_name(self) -> str:
        """Display name of the signed-in user (empty while signed out)."""
        user = self.authenticated_user
        return user.display_name if user is not None else ""

    @property
    def authenticated_role_name(self) -> str:
        """Role name of the signed-in user (empty while signed out)."""
        user = self.authenticated_user
        return user.role_name if user is not None else ""
