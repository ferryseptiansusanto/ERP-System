# ---- file: modules/plugin_manager/plugin_manager_logic.py ----
from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Callable, Optional, Set, Tuple

from core.base_logic import BaseLogic
from modules.plugin_manager.plugin_manager_state import PluginSnapshot, PluginState

if TYPE_CHECKING:
    from core.permissions import EffectivePermissions

logger = logging.getLogger(__name__)


#: Plugin catalogue known to the shell. It lives in the logic layer (not in the
#: state) so the state only carries what the UI renders. ``is_installed`` here is
#: the *default* for a fresh process; the live status is the in-memory set held
#: by :class:`PluginLogic`. Replace this tuple with a repository query once a
#: plugin table exists; no schema change is made here.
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

    Install status is **volatile**: the live flags live in this process only
    (``self._installed``) because the system has no plugin table yet. No table,
    column, or migration backs them, so nothing is persisted — restarting the
    application resets every plugin to the ``is_installed`` default declared in
    :data:`PLUGIN_CATALOG`, and another process never sees this state.

    Both actions are permission-checked through :class:`BaseLogic` and report
    their outcome through the standard ``error_message``/``success_message``
    fields, so the view stays a pure function of the state.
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
        """Rebuild the plugin list from the in-memory set and notify the view."""
        self._sync_state()
        self._notify()

    def install_plugin(self, plugin_id: str) -> None:
        """Mark ``plugin_id`` as installed for the rest of the process.

        The flag is volatile and in-memory: there is no plugin table and no
        migration behind it, so it is lost on restart and never shared between
        processes. Requires the ``update`` permission; a rejected request does
        not raise — ``ValueError`` is mapped to ``state.error_message`` and
        ``refresh()`` still runs so the view never shows a stale list.
        """
        self._apply_install_state(plugin_id, installed=True)

    def uninstall_plugin(self, plugin_id: str) -> None:
        """Drop ``plugin_id`` from the in-memory installed set.

        Same contract as :meth:`install_plugin`: the status is volatile and
        in-memory (no table, no migration), the ``update`` permission is
        required, failures land in ``state.error_message`` instead of raising,
        and ``refresh()`` always runs last.
        """
        self._apply_install_state(plugin_id, installed=False)

    # ------------------------------------------------------------------
    # Internals
    # ------------------------------------------------------------------
    def _apply_install_state(self, plugin_id: str, installed: bool) -> None:
        """Flip one plugin flag, mapping ``ValueError`` to the state.

        Both public handlers share this path so install and uninstall cannot
        drift apart: clear the messages, check the permission, resolve the
        plugin, mutate the in-memory set, then ``refresh()`` once. The refresh
        also runs after a rejected request, so the view always renders the
        current (unchanged) list together with the error message.
        """
        self.state.error_message = ""
        self.state.success_message = ""
        try:
            self._require("update")
            plugin = self._get_plugin(plugin_id)
        except ValueError as exc:
            logger.warning("Plugin request rejected: %s", exc)
            self.state.error_message = str(exc)
        else:
            self._store_install_state(plugin, installed)
        self.refresh()

    def _store_install_state(self, plugin: PluginSnapshot, installed: bool) -> None:
        """Record the flag in memory and build the matching success message."""
        if installed:
            self._installed.add(plugin.id)
            self.state.success_message = f"Berhasil meng-install modul: {plugin.name}"
            return
        self._installed.discard(plugin.id)
        self.state.success_message = f"Berhasil menghapus modul: {plugin.name}"

    def _sync_state(self) -> None:
        """Project the catalogue + in-memory set into the UI state."""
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
        """Return the catalogue entry for ``plugin_id``.

        The id is trimmed at this boundary so a blank value from the view is
        reported as an unknown plugin instead of matching nothing silently.

        Raises:
            ValueError: when the catalogue has no plugin with that id.
        """
        key = (plugin_id or "").strip()
        for plugin in PLUGIN_CATALOG:
            if plugin.id == key:
                return plugin
        raise ValueError("Modul tidak ditemukan.")

    def _notify(self) -> None:
        if self.on_change:
            self.on_change()
