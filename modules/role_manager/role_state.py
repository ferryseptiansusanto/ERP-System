from __future__ import annotations
from uuid import UUID

from dataclasses import dataclass, field
from typing import Dict, List, Optional


@dataclass
class RoleItem:
    """Lightweight snapshot of a role for UI rendering."""

    id: UUID
    code: str
    name: str
    description: str
    is_active: bool
    permission_count: int
    hierarchy_level: int
    scope_type: str


@dataclass(frozen=True)
class PermissionActionItem:
    """One action cell of the permission matrix."""

    key: str
    label: str
    code: str
    permission_id: Optional[UUID] = None
    assigned: bool = False
    role_count: int = 0


@dataclass
class ModulePermissionRow:
    """All permission actions exposed by a single module."""

    module_id: str
    title: str
    category_id: str
    category_title: str
    actions: List[PermissionActionItem] = field(default_factory=list)


def group_by_category(
    rows: List[ModulePermissionRow],
) -> List[tuple[str, List[ModulePermissionRow]]]:
    """Group matrix rows by category, keeping the catalog order."""
    grouped: Dict[str, List[ModulePermissionRow]] = {}
    for row in rows:
        grouped.setdefault(row.category_title, []).append(row)
    return list(grouped.items())


@dataclass
class RoleState:
    """In-memory state for the Role & Permission management module."""

    roles: List[RoleItem] = field(default_factory=list)
    # Fixed permission catalog (module -> actions) with usage counts.
    catalog: List[ModulePermissionRow] = field(default_factory=list)
    # Acting user's hierarchy level for the current session (0 = unrestricted).
    acting_level: int = 0
    search_query: str = ""
    is_loading: bool = False
    error_message: str = ""
    success_message: str = ""