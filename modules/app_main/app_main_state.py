# ---- file: modules/app_main/app_main_state.py ----
from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Callable, List, Optional
from uuid import UUID

if TYPE_CHECKING:
    from model.models import User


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


@dataclass(frozen=True)
class LocationOption:
    key: str
    company_id: Optional[UUID]
    branch_id: Optional[UUID]
    label: str
    is_consolidated: bool = False


class AppMainState:
    def __init__(self) -> None:
        self.categories: List[AppCategory] = []
        self.active_category_index: int = 0
        self.active_module_index: int = 0
        self.submenu_visible: bool = True
        # False while the initial database connection is being warmed up.
        self.ready: bool = False
        # None until the login module authenticates a user; navigation stays
        # locked while this is None.
        self.current_user: Optional["User"] = None
        self.location_options: List[LocationOption] = []
        self.active_location_key: Optional[str] = None
        self.location_error_message: str = ""
        # True shows the role dashboard instead of a module view.
        self.show_dashboard: bool = True

    @property
    def is_authenticated(self) -> bool:
        """True once a user has successfully logged in."""
        return self.current_user is not None

    @property
    def active_location(self) -> Optional[LocationOption]:
        return next(
            (
                option
                for option in self.location_options
                if option.key == self.active_location_key
            ),
            None,
        )
