from __future__ import annotations

from dataclasses import dataclass, field
from typing import List, Optional


@dataclass
class RoleItem:
    """Lightweight snapshot of a role for UI rendering."""

    id: int
    name: str
    code: str


@dataclass
class UserItem:
    """Lightweight snapshot of a user for UI rendering."""

    id: int
    username: str
    email: str
    full_name: str
    role_id: Optional[int]
    role_name: str
    is_active: bool


@dataclass
class UserState:
    """In-memory state for the User Management module."""

    users: List[UserItem] = field(default_factory=list)
    roles: List[RoleItem] = field(default_factory=list)
    search_query: str = ""
    is_loading: bool = False
    error_message: str = ""
    success_message: str = ""
