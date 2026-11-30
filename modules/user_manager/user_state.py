from __future__ import annotations

from dataclasses import dataclass, field
from typing import List, Optional
from uuid import UUID


@dataclass
class RoleItem:
    """Lightweight snapshot of a role for UI rendering."""

    id: UUID
    name: str
    code: str
    hierarchy_level: int = 4
    scope_type: str = "BRANCH"


@dataclass
class CompanyItem:
    """Company option for a user's assignment."""

    id: UUID
    name: str


@dataclass
class BranchItem:
    """Branch option belonging to a company."""

    id: UUID
    company_id: UUID
    name: str


@dataclass
class PermissionItem:
    """Permission option for a direct user override."""

    id: UUID
    code: str
    module_name: str
    description: Optional[str]


@dataclass
class AssignmentInput:
    """Validated-form data for one company assignment."""

    company_id: UUID
    is_all_branches: bool
    branch_ids: List[UUID]
    role_ids: List[UUID]
    is_default: bool
    default_branch_id: Optional[UUID]


@dataclass
class PermissionOverrideInput:
    """Permission effect selected for an individual user."""

    permission_id: UUID
    effect: str


@dataclass
class AssignmentData:
    """Existing company assignment loaded for editing."""

    company_id: UUID
    is_all_branches: bool
    branch_ids: List[UUID] = field(default_factory=list)
    role_ids: List[UUID] = field(default_factory=list)
    is_default: bool = False
    default_branch_id: Optional[UUID] = None


@dataclass
class PermissionOverrideData:
    """Existing direct permission override loaded for editing."""

    permission_id: UUID
    effect: str


@dataclass
class UserEditorData:
    """Catalog data and existing assignments used by the editor dialog."""

    companies: List[CompanyItem] = field(default_factory=list)
    branches: List[BranchItem] = field(default_factory=list)
    permissions: List[PermissionItem] = field(default_factory=list)
    assignments: List[AssignmentData] = field(default_factory=list)
    permission_overrides: List[PermissionOverrideData] = field(default_factory=list)


@dataclass
class UserItem:
    """Lightweight snapshot of a user for UI rendering."""

    id: UUID
    username: str
    email: str
    full_name: str
    role_id: Optional[UUID]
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
