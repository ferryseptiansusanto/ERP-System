from __future__ import annotations

import flet as ft
from typing import TYPE_CHECKING, Optional

from core.base_module import BaseModule
from modules.login.login_state import UserSnapshot
from modules.master_data.company.company_logic import CompanyLogic
from modules.master_data.company.company_state import CompanyState
from modules.master_data.company.company_view import CompanyView

if TYPE_CHECKING:
    from core.permissions import EffectivePermissions


class CompanyCoordinator(BaseModule):
    def __init__(
        self,
        page: ft.Page,
        current_user: Optional[UserSnapshot] = None,
        permissions: Optional["EffectivePermissions"] = None,
    ) -> None:
        self.page = page
        self.state = CompanyState()
        self.logic = CompanyLogic(
            state=self.state,
            on_change=self._on_state_change,
            user_id=current_user.id if current_user else None,
            is_global_admin=self._is_global_admin(current_user),
            permissions=permissions,
        )
        self.view = CompanyView(page=self.page, state=self.state, logic=self.logic)

    @staticmethod
    def _is_global_admin(user: Optional[UserSnapshot]) -> bool:
        """Holding-level admins manage every company, not only their own.

        Reads only the plain values of ``UserSnapshot``: ``role`` there is the
        ``RoleSnapshot`` copied while the login session was open, never a lazy
        ORM relationship.
        """
        if user is None:
            return False
        if user.is_superadmin or user.is_superuser:
            return True
        role = user.__dict__.get("role")
        if role is None:
            return False
        return role.hierarchy_level == 1 and role.scope_type == "GLOBAL"

    @property
    def module_id(self) -> str:
        return "master_data_company"

    @property
    def title(self) -> str:
        return "Perusahaan"

    @property
    def icon(self) -> ft.Icons:
        return ft.Icons.BUSINESS

    def get_main_view(self) -> ft.Control:
        self.logic.refresh()
        return self.view

    def _on_state_change(self) -> None:
        self.view.render()
