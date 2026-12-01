from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, List


@dataclass
class DashboardMetric:
    """One KPI card rendered on the dashboard."""

    key: str
    label: str
    value: str
    caption: str = ""
    icon: Any = None
    tone: str = "neutral"


@dataclass(frozen=True)
class DashboardAction:
    """A shortcut that navigates to a module from the dashboard."""

    key: str
    label: str
    description: str
    icon: Any
    category_id: str
    module_id: str


@dataclass(frozen=True)
class DashboardSection:
    """A read-only table with recent documents."""

    key: str
    title: str
    columns: List[str]
    rows: List[List[str]] = field(default_factory=list)
    empty_message: str = "Belum ada data."


@dataclass
class DashboardState:
    """In-memory state of the landing dashboard (UI-scoped data only)."""

    role_code: str = "default"
    role_name: str = ""
    user_name: str = ""
    title: str = "Dashboard"
    subtitle: str = ""
    greeting: str = ""
    metrics: List[DashboardMetric] = field(default_factory=list)
    actions: List[DashboardAction] = field(default_factory=list)
    sections: List[DashboardSection] = field(default_factory=list)
    is_loading: bool = False
    error_message: str = ""
