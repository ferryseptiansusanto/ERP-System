# ---- file: modules/app_main/app_main_logic.py ----
from __future__ import annotations

from typing import TYPE_CHECKING, Callable, List, Optional

from modules.app_main.app_main_state import (
    AppCategory,
    AppMainState,
    LocationOption,
)

if TYPE_CHECKING:
    from model.models import User


class AppMainLogic:
    def __init__(self, state: AppMainState) -> None:
        self.state = state
        self.on_change: Optional[Callable[[], None]] = None

    def set_categories(self, categories: List[AppCategory]) -> None:
        self.state.categories = categories
        self._notify_change()

    def set_current_user(self, user: Optional["User"]) -> None:
        """Store the authenticated user and unlock/lock the navigation."""
        self.state.current_user = user
        self.state.show_dashboard = True
        if user is None:
            self.state.location_options = []
            self.state.active_location_key = None
            self.state.location_error_message = ""
        if user is not None:
            self.state.active_category_index = 0
            self.state.active_module_index = 0
            self.state.submenu_visible = True
        self._notify_change()

    def set_location_options(
        self, options: List[LocationOption], default_key: Optional[str]
    ) -> None:
        self.state.location_options = options
        valid_keys = {option.key for option in options}
        if default_key in valid_keys:
            self.state.active_location_key = default_key
        else:
            self.state.active_location_key = options[0].key if options else None
        self._notify_change()

    def select_location(self, key: str) -> bool:
        if not self.state.is_authenticated:
            return False
        if not any(option.key == key for option in self.state.location_options):
            return False
        if self.state.active_location_key == key:
            return True
        self.state.active_location_key = key
        self._notify_change()
        return True

    def logout(self) -> None:
        """Drop the current session, which locks every menu again."""
        self.set_current_user(None)

    def show_dashboard_view(self) -> None:
        """Select the role dashboard as the visible content."""
        if not self.state.is_authenticated:
            return
        self.state.show_dashboard = True
        self._notify_change()

    def open_module(self, category_id: str, module_id: str) -> bool:
        """Select a module by id, used by dashboard shortcuts.

        Returns ``True`` when the module exists and is now visible.
        """
        if not self.state.is_authenticated:
            return False

        for category_index, category in enumerate(self.state.categories):
            if category.id != category_id:
                continue
            for module_index, module in enumerate(category.modules):
                if module.id != module_id:
                    continue
                self.state.active_category_index = category_index
                self.state.active_module_index = module_index
                self.state.submenu_visible = True
                self.state.show_dashboard = False
                self._notify_change()
                return True
            break
        return False

    def set_category_index(self, index: int) -> None:
        if not self.state.is_authenticated:
            return
        if not (0 <= index < len(self.state.categories)):
            return

        # Clicking the active category again toggles the submenu visibility.
        if self.state.active_category_index == index:
            self.toggle_submenu()
            return

        self.state.active_category_index = index
        self.state.active_module_index = 0
        self.state.submenu_visible = True
        self.state.show_dashboard = False
        self._notify_change()

    def toggle_submenu(self) -> None:
        if not self.state.is_authenticated:
            return
        self.state.submenu_visible = not self.state.submenu_visible
        self._notify_change()

    def mark_ready(self) -> None:
        """Signal that the initial database warm-up finished."""
        self.state.ready = True
        self._notify_change()

    def set_module_index(self, index: int) -> None:
        if not self.state.is_authenticated:
            return
        if (
            self.state.active_module_index != index
            or self.state.show_dashboard
        ):
            self.state.active_module_index = index
            self.state.show_dashboard = False
            self._notify_change()

    def get_active_module(self):
        """Return the ModuleSpec of the active module in the active category."""
        if not self.state.is_authenticated:
            return None
        category = self._get_active_category()
        if category is None or not category.modules:
            return None
        index = self.state.active_module_index
        if 0 <= index < len(category.modules):
            return category.modules[index]
        return None

    def _get_active_category(self) -> Optional[AppCategory]:
        if not self.state.categories:
            return None
        index = self.state.active_category_index
        if 0 <= index < len(self.state.categories):
            return self.state.categories[index]
        return None

    def _notify_change(self) -> None:
        if self.on_change:
            self.on_change()