# ---- file: modules/group/group_coordinator.py ----
"""Coordinator for the Grup & Kepemilikan module.

Assembles state/logic/view and implements :class:`~core.base_module.BaseModule`.
The shell passes ``scope`` and ``permissions`` so the module obeys the same
permission catalog and read-only group-mode rule as every other screen.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Optional

import flet as ft

from core.base_module import BaseModule
from modules.group.group_logic import GroupLogic
from modules.group.group_state import GroupState
from modules.group.group_view import GroupView

if TYPE_CHECKING:
    from core.access_scope import AccessScope
    from core.permissions import EffectivePermissions


class GroupCoordinator(BaseModule):
    def __init__(
        self,
        page: ft.Page,
        permissions: Optional["EffectivePermissions"] = None,
        scope: Optional["AccessScope"] = None,
    ) -> None:
        self.page = page
        self.state = GroupState()
        self.logic = GroupLogic(
            state=self.state,
            on_change=self._on_state_change,
            permissions=permissions,
            scope=scope,
        )
        self.view = GroupView(page=self.page, state=self.state, logic=self.logic)

    @property
    def module_id(self) -> str:
        return "group_ownership"

    @property
    def title(self) -> str:
        return "Grup & Kepemilikan"

    @property
    def icon(self) -> ft.Icons:
        return ft.Icons.HUB

    def get_main_view(self) -> ft.Control:
        self.logic.refresh()
        return self.view

    def _on_state_change(self) -> None:
        self.view.render()
