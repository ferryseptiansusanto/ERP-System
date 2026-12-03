from __future__ import annotations

from typing import Callable, Optional

import flet as ft

from core.access_scope import AccessScope
from core.base_module import BaseModule
from modules.dashboard.dashboard_logic import DashboardLogic
from modules.dashboard.dashboard_state import DashboardAction, DashboardState
from modules.dashboard.dashboard_view import DashboardView
from modules.login.login_state import UserSnapshot


class DashboardCoordinator(BaseModule):
    """Role-aware landing dashboard shown right after a successful login."""

    def __init__(
        self,
        page: ft.Page,
        user: Optional[UserSnapshot],
        on_action: Optional[Callable[[DashboardAction], None]] = None,
        scope: Optional[AccessScope] = None,
    ) -> None:
        self.page = page
        self.user = user
        self.scope = scope
        self.state = DashboardState()
        # DashboardView registers itself as the change listener and re-renders
        # every time the logic reloads the dashboard data.
        self.logic = DashboardLogic(
            state=self.state, user=self.user, scope=self.scope
        )
        self.view = DashboardView(logic=self.logic, on_action=on_action)

    @property
    def module_id(self) -> str:
        return "dashboard"

    @property
    def title(self) -> str:
        return "Dashboard"

    @property
    def icon(self) -> ft.Icons:
        return ft.Icons.SPACE_DASHBOARD

    def get_main_view(self) -> ft.Control:
        self.logic.refresh()
        return self.view
