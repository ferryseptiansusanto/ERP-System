# ---- file: modules/app_main/app_main_logic.py ----
from __future__ import annotations

from typing import Callable, List, Optional

from modules.app_main.app_main_state import AppCategory, AppMainState


class AppMainLogic:
    def __init__(self, state: AppMainState) -> None:
        self.state = state
        self.on_change: Optional[Callable[[], None]] = None

    def set_categories(self, categories: List[AppCategory]) -> None:
        self.state.categories = categories
        self._notify_change()

    def set_category_index(self, index: int) -> None:
        if not (0 <= index < len(self.state.categories)):
            return

        # Clicking the active category again toggles the submenu visibility.
        if self.state.active_category_index == index:
            self.toggle_submenu()
            return

        self.state.active_category_index = index
        self.state.active_module_index = 0
        self.state.submenu_visible = True
        self._notify_change()

    def toggle_submenu(self) -> None:
        self.state.submenu_visible = not self.state.submenu_visible
        self._notify_change()

    def mark_ready(self) -> None:
        """Signal that the initial database warm-up finished."""
        self.state.ready = True
        self._notify_change()

    def set_module_index(self, index: int) -> None:
        if self.state.active_module_index != index:
            self.state.active_module_index = index
            self._notify_change()

    def get_active_module(self):
        """Return the ModuleSpec of the active module in the active category."""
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