# ---- file: modules/app_main/app_main_state.py ----
from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Callable, List, Optional
from uuid import UUID

if TYPE_CHECKING:
    from core.permissions import EffectivePermissions
    from modules.login.login_state import UserSnapshot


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


@dataclass
class AppMainState:
    """In-memory state of the application shell (UI-scoped data only)."""

    categories: List[AppCategory] = field(default_factory=list)
    active_category_index: int = 0
    active_module_index: int = 0
    submenu_visible: bool = True
    # False while the initial database connection is being warmed up.
    ready: bool = False
    # None until the login module authenticates a user; navigation stays
    # locked while this is None. Holds a plain ``UserSnapshot`` (never the ORM
    # entity), so reading it never touches a closed session.
    current_user: Optional["UserSnapshot"] = None
    location_options: List[LocationOption] = field(default_factory=list)
    active_location_key: Optional[str] = None
    location_error_message: str = ""
    # Effective permissions for the current user in the active location.
    # None means "not resolved yet"; an empty set means deny-all.
    permissions: Optional["EffectivePermissions"] = None
    # True shows the role dashboard instead of a module view.
    show_dashboard: bool = True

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

    def can(self, code: str) -> bool:
        """Return ``True`` when the active context allows ``code``.

        Deny-by-default: while permissions are unresolved nothing is allowed.
        """
        permissions = self.permissions
        if permissions is None:
            return False
        return permissions.allows(code)

    def can_action(self, module_id: str, action: str) -> bool:
        """Return ``True`` when the active context allows ``module.action``."""
        return self.can(f"{module_id}.{action}")

    def can_view_module(self, module_id: str) -> bool:
        """Return ``True`` when the module may be opened at all."""
        return self.can_action(module_id, "view")

    def permissions_resolved(self) -> bool:
        """True once the permission set for this session has been loaded."""
        return self.permissions is not None
