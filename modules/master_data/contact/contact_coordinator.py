# ---- file: modules/master_data/contact/contact_coordinator.py ----
from __future__ import annotations

from typing import TYPE_CHECKING, Optional

import flet as ft

from core.base_module import BaseModule
from modules.master_data.contact.contact_logic import ContactLogic
from modules.master_data.contact.contact_state import ContactState
from modules.master_data.contact.contact_view import ContactView

if TYPE_CHECKING:
    from core.permissions import EffectivePermissions


class ContactCoordinator(BaseModule):
    def __init__(
        self,
        page: ft.Page,
        permissions: Optional["EffectivePermissions"] = None,
    ) -> None:
        self.page = page
        self.state = ContactState()
        self.logic = ContactLogic(
            state=self.state,
            on_change=self._on_state_change,
            permissions=permissions,
        )
        self.view = ContactView(page=self.page, state=self.state, logic=self.logic)

    @property
    def module_id(self) -> str:
        return "master_data_contact"

    @property
    def title(self) -> str:
        return "Kontak"

    @property
    def icon(self) -> ft.Icons:
        return ft.Icons.CONTACTS

    def get_main_view(self) -> ft.Control:
        self.logic.refresh()
        return self.view

    def _on_state_change(self) -> None:
        self.view.render()
