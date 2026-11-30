from __future__ import annotations

from dataclasses import dataclass, field
from typing import List
from uuid import UUID


@dataclass
class CompanySnapshot:
    """Company data prepared for rendering in the UI."""

    id: UUID
    code: str
    name: str
    tax_id: str
    address: str
    phone: str
    email: str
    currency_code: str
    is_active: bool
    can_manage: bool = False


@dataclass
class BranchSnapshot:
    """Branch data prepared for rendering in the UI."""

    id: UUID
    company_id: UUID
    code: str
    name: str
    is_active: bool
    can_manage: bool


@dataclass
class CompanyState:
    """In-memory state for the Company module."""

    companies: List[CompanySnapshot] = field(default_factory=list)
    accessible_companies: List[CompanySnapshot] = field(default_factory=list)
    branches: List[BranchSnapshot] = field(default_factory=list)
    selected_company_id: UUID | None = None
    can_create_company: bool = False
    can_delete_company: bool = False
    can_manage_selected_company: bool = False
    search_query: str = ""
    is_loading: bool = False
    error_message: str = ""
    success_message: str = ""
