# ---- file: core/base_logic.py ----
from typing import Any, Callable

class BaseLogic:
    """Kelas induk untuk seluruh *_logic.py agar tidak menulis setter berulang."""
    
    def __init__(self, state: Any, on_change: Callable[[], None]):
        self.state = state
        self.on_change = on_change

    def set_field( self, field_name: str, value: Any, 
                  auto_strip: bool = False, refresh_ui: bool = False
    ) -> None:
        if not hasattr(self.state, field_name):
            raise AttributeError(
                f"Atribut '{field_name}' tidak ditemukan di {type(self.state).__name__}"
            )

        if auto_strip and isinstance(value, str):
            value = value.strip()

        setattr(self.state, field_name, value)

        # Otomatis bersihkan pesan error jika state memiliki atribut error_message
        if getattr(self.state, "error_message", ""):
            self.state.error_message = ""
            refresh_ui = True

        if refresh_ui and self.on_change:
            self.on_change()