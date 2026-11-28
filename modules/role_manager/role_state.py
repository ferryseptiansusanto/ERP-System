from __future__ import annotations

from dataclasses import dataclass, field
from typing import List


@dataclass
class RoleItem:
    """Lightweight snapshot of a role for UI rendering."""

    id: int
    code: str
    name: str
    description: str
    is_active: bool
    permission_count: int


@dataclass
class PermissionItem:
    """Lightweight snapshot of a permission for UI rendering."""

    id: int
    code: str
    module_name: str
    description: str


@dataclass
class RoleState:
    """In-memory state for the Role & Permission management module."""

    roles: List[RoleItem] = field(default_factory=list)
    permissions: List[PermissionItem] = field(default_factory=list)
    search_query: str = ""
    is_loading: bool = False
    error_message: str = ""
    success_message: str = ""
