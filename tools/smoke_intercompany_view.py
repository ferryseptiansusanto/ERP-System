"""Standalone smoke test for the intercompany view controls.

Not a pytest test: it is meant to be run once during development to prove that
every Flet control in the view can be constructed with the installed Flet
version. ``IntercompanyView.update()`` raises ``RuntimeError`` for a control that
is not attached to a page, which the view already swallows.
"""
from __future__ import annotations

import sys
from pathlib import Path
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from modules.intercompany.intercompany_logic import IntercompanyLogic
from modules.intercompany.intercompany_state import IntercompanyState
from modules.intercompany.intercompany_view import IntercompanyView


class DummyPage:
    def __init__(self) -> None:
        self.dialogs = []

    def show_dialog(self, dialog) -> None:
        self.dialogs.append(dialog)

    def pop_dialog(self) -> None:
        if self.dialogs:
            self.dialogs.pop()


def main() -> None:
    page = DummyPage()
    state = IntercompanyState()
    logic = IntercompanyLogic(state=state, on_change=lambda: None)
    view = IntercompanyView(page=page, state=state, logic=logic)

    # A selected group enables the write buttons and the dialog fields.
    state.selected_group_id = uuid4()
    state.selected_group_label = "DEMO - Grup Uji"
    state.reporting_currency = "IDR"
    state.error_message = "contoh error"
    view.render()
    view._open_transaction_dialog()
    view._confirm_eliminate()
    assert len(page.dialogs) == 2, "dialog tidak terbentuk"
    print("intercompany view smoke test OK")


if __name__ == "__main__":
    main()
