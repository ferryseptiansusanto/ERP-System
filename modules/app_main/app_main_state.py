# ---- file: modules/app_main/app_main_state.py ----
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, List


@dataclass
class ModuleSpec:
    """Metadata + lazy factory for one module inside a category.

    The coordinator instance is created on demand (when the module is opened),
    never at application startup. Building a Flet view is expensive and several
    views query the database from their constructor/``refresh()``, so eager
    creation made startup feel very heavy.
    """

    id: str
    title: str
    icon: Any
    factory: Callable[[], Any]


@dataclass
class AppCategory:
    """A top-level navigation group that contains related modules."""

    id: str
    title: str
    icon: Any
    modules: List[ModuleSpec] = field(default_factory=list)


class AppMainState:
    def __init__(self) -> None:
        self.categories: List[AppCategory] = []
        self.active_category_index: int = 0
        self.active_module_index: int = 0
        self.submenu_visible: bool = True
        # False while the initial database connection is being warmed up.
        self.ready: bool = False