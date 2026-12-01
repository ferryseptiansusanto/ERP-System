# ---- file: core/base_logic.py ----
from typing import TYPE_CHECKING, Any, Callable, Optional

from core.access_scope import AccessScope
from core.context import context_manager

if TYPE_CHECKING:
    from core.permissions import EffectivePermissions


class BaseLogic:
    """Kelas induk untuk seluruh *_logic.py agar tidak menulis setter berulang.

    Also carries the optional permission set for the signed-in user, so action
    handlers can refuse work the user is not allowed to perform, and the data
    scope of the active company/branch/group context.

    ``scope`` may be injected by the coordinator (the shell passes the scope of
    the active location). When it is not injected, :attr:`scope` resolves it
    from :data:`core.context.context_manager` on first use and raises
    ``RuntimeError`` if no context has been published yet — there is no silent
    fallback to an unrestricted scope.
    """

    #: Catalog id of the module, e.g. ``sales_invoice``. Set by subclasses.
    module_id: str = ""

    def __init__(
        self,
        state: Any,
        on_change: Callable[[], None],
        permissions: Optional["EffectivePermissions"] = None,
        scope: Optional[AccessScope] = None,
    ):
        self.state = state
        self.on_change = on_change
        self.permissions = permissions
        self._scope = scope

    # ------------------------------------------------------------------
    # Data scope
    # ------------------------------------------------------------------
    @property
    def scope(self) -> AccessScope:
        """Active data scope for this logic instance.

        Raises:
            RuntimeError: when no scope was injected and no context is active.
        """
        if self._scope is None:
            self._scope = context_manager.get().to_scope()
        return self._scope

    @scope.setter
    def scope(self, value: AccessScope) -> None:
        """Re-point the scope (used when the user switches location)."""
        self._scope = value

    def has_scope(self) -> bool:
        """True when a scope was injected or already resolved."""
        return self._scope is not None

    # ------------------------------------------------------------------
    # Permission helpers
    # ------------------------------------------------------------------
    #: Actions that modify data; forbidden while the context is in group mode.
    WRITE_ACTIONS = frozenset({"create", "update", "delete"})

    def is_read_only(self) -> bool:
        """True when the active context is the read-only consolidation group.

        Group mode spans every company at once, so there is no single owner to
        stamp on a new row and no single company to accept an update
        (``11-context-switching.md``). Views use this to hide/disable write
        actions; ``_mutate`` enforces it for real via
        :meth:`AccessScope.require_writable`.
        """
        scope = self._scope
        if scope is None:
            context = context_manager.peek()
            if context is None:
                return False
            scope = context.to_scope()
        return scope.is_group_mode

    def require_writable(self, action: str = "menyimpan data") -> None:
        """Refuse a write while the active context is the read-only group mode.

        Unlike :attr:`scope` this never raises when no context has been
        published (scripts, tests, and the login flow before a context
        exists), so it is safe to call at the top of every ``_mutate`` wrapper.
        """
        scope = self._scope
        if scope is None:
            context = context_manager.peek()
            if context is None:
                return
            scope = context.to_scope()
        scope.require_writable(action)

    def can(self, action: str) -> bool:
        """Return ``True`` when the user may perform ``action`` here.

        Write actions are refused in group mode regardless of the permission
        set, so the UI and the logic layer agree on the read-only rule.
        """
        if action in self.WRITE_ACTIONS and self.is_read_only():
            return False
        permissions = self.permissions
        if permissions is None or not self.module_id:
            return True
        return permissions.allows_action(self.module_id, action)

    def deny_reason(self, action: str) -> str:
        """User-facing message explaining a denied action."""
        if action in self.WRITE_ACTIONS and self.is_read_only():
            return (
                "Mode grup hanya untuk melihat laporan konsolidasi. Pilih "
                "perusahaan atau cabang aktif terlebih dahulu."
            )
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