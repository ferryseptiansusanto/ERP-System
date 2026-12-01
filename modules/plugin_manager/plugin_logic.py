# ---- file: modules/plugin_manager/plugin_logic.py ----
from __future__ import annotations

from typing import TYPE_CHECKING, Callable, Optional, Set, Tuple

from core.base_logic import BaseLogic
from modules.plugin_manager.plugin_state import PluginSnapshot, PluginState

if TYPE_CHECKING:
    from core.permissions import EffectivePermissions


#: Plugin catalogue known to the shell. It lives in the logic layer (not in the
#: state) so the state only carries what the UI renders. Replace this tuple with
#: a repository query once a plugin table exists; no schema change is made here.
PLUGIN_CATALOG: Tuple[PluginSnapshot, ...] = (
    PluginSnapshot(
        id="accounting",
        name="Accounting & Finance",
        description="Modul akuntansi lengkap dengan COA dan Jurnal Umum.",
        version="1.0.0",
        is_installed=True,
    ),
    PluginSnapshot(
        id="inventory",
        name="Inventory Management",
        description="Pengelolaan stok barang, gudang, dan mutasi barang.",
        version="1.1.0",
    ),
    PluginSnapshot(
        id="pos",
        name="Point of Sales (POS)",
        description="Modul kasir dan penjualan ritel cepat.",
        version="2.0.0",
    ),
)


class PluginLogic(BaseLogic):
    """Business logic for the Plugin Manager module.

    The catalogue is still held in memory because the system has no plugin
    table yet, so install/uninstall only flips an in-memory flag. The actions
    are permission-checked through :class:`BaseLogic` and report their outcome
    through the standard ``error_message``/``success_message`` fields.
    """

    module_id = "plugin_manager"

    def __init__(
        self,
        state: PluginState,
        on_change: Optional[Callable[[], None]] = None,
        permissions: Optional["EffectivePermissions"] = None,
    ) -> None:
        super().__init__(state, on_change or (lambda: None), permissions=permissions)
        self._installed: Set[str] = {
            plugin.id for plugin in PLUGIN_CATALOG if plugin.is_installed
        }
        # Only mutate the state here: the view does not exist yet, so this must
        # not notify the listener.
        self._sync_state()

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------
    def refresh(self) -> None:
        """Rebuild the rendered plugin list and notify the view."""
        self._sync_state()
        self._notify()

    def install_plugin(self, plugin_id: str) -> None:
        """Mark a plugin as installed (in memory)."""
        self._set_installed(plugin_id, installed=True)

    def uninstall_plugin(self, plugin_id: str) -> None:
        """Mark a plugin as removed (in memory)."""
        self._set_installed(plugin_id, installed=False)

    # ------------------------------------------------------------------
    # Internals
    # ------------------------------------------------------------------
    def _set_installed(self, plugin_id: str, installed: bool) -> None:
        self.state.error_message = ""
        self.state.success_message = ""
        try:
            self._require("update")
            plugin = self._get_plugin(plugin_id)
            if installed:
                self._installed.add(plugin.id)
                self.state.success_message = (
                    f"Berhasil meng-install modul: {plugin.name}"
                )
            else:
                self._installed.discard(plugin.id)
                self.state.success_message = f"Berhasil menghapus modul: {plugin.name}"
        except ValueError as exc:
            self.state.error_message = str(exc)
        self.refresh()

    def _sync_state(self) -> None:
        """Project the catalogue + installed set into the state."""
        self.state.plugins = [
            PluginSnapshot(
                id=plugin.id,
                name=plugin.name,
                description=plugin.description,
                version=plugin.version,
                is_installed=plugin.id in self._installed,
            )
            for plugin in PLUGIN_CATALOG
        ]
        self.state.status_message = (
            self.state.error_message or self.state.success_message
        )

    @staticmethod
    def _get_plugin(plugin_id: str) -> PluginSnapshot:
        for plugin in PLUGIN_CATALOG:
            if plugin.id == plugin_id:
                return plugin
        raise ValueError("Modul tidak ditemukan.")

    def _notify(self) -> None:
        if self.on_change:
            self.on_change()
