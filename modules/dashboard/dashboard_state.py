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


class DashboardState:
    """In-memory state of the landing dashboard."""

    def __init__(self) -> None:
        self.role_code: str = "default"
        self.role_name: str = ""
        self.user_name: str = ""
        self.title: str = "Dashboard"
        self.subtitle: str = ""
        self.greeting: str = ""
        self.metrics: List[DashboardMetric] = []
        self.actions: List[DashboardAction] = []
        self.sections: List[DashboardSection] = []
        self.is_loading: bool = False
        self.error_message: str = ""
