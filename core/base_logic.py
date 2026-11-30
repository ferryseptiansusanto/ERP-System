# ---- file: core/base_logic.py ----
from typing import TYPE_CHECKING, Any, Callable, Optional

if TYPE_CHECKING:
    from core.permissions import EffectivePermissions


class BaseLogic:
    """Kelas induk untuk seluruh *_logic.py agar tidak menulis setter berulang.

    Also carries the optional permission set for the signed-in user, so action
    handlers can refuse work the user is not allowed to perform. When
    ``permissions`` is ``None`` (scripts, tests) the legacy behaviour applies
    and nothing is blocked.
    """

    #: Catalog id of the module, e.g. ``sales_invoice``. Set by subclasses.
    module_id: str = ""

    def __init__(
        self,
        state: Any,
        on_change: Callable[[], None],
        permissions: Optional["EffectivePermissions"] = None,
    ):
        self.state = state
        self.on_change = on_change
        self.permissions = permissions

    # ------------------------------------------------------------------
    # Permission helpers
    # ------------------------------------------------------------------
    def can(self, action: str) -> bool:
        """Return ``True`` when the user may perform ``action`` here."""
        permissions = self.permissions
        if permissions is None or not self.module_id:
            return True
        return permissions.allows_action(self.module_id, action)

    def deny_reason(self, action: str) -> str:
        """User-facing message explaining a denied action."""
        labels = {
            "view": "melihat",
            "create": "menambah",
            "update": "mengubah",
            "delete": "menghapus",
        }
        return (
            f"Anda tidak memiliki izin {labels.get(action, action)} data "
            f"pada modul ini."
        )

    def _require(self, action: str) -> None:
        """Abort the current operation when ``action`` is not permitted.

        Raises :class:`ValueError` (not :class:`PermissionError`) so the
        existing ``_mutate`` wrappers surface the message to the user instead
        of falling through to the generic error handler. Programmatic callers
        should use :meth:`can` for branching.
        """
        if not self.can(action):
            raise ValueError(self.deny_reason(action))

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