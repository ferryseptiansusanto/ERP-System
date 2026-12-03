# ---- file: modules/plugin_manager/plugin_manager_state.py ----
from __future__ import annotations

from dataclasses import dataclass, field
from typing import List


@dataclass(frozen=True)
class PluginSnapshot:
    """One plugin entry rendered by the Plugin Manager."""

    id: str
    name: str
    description: str
    version: str
    is_installed: bool = False


@dataclass
class PluginState:
    """In-memory state for the Plugin Manager module (UI-scoped data only)."""

    plugins: List[PluginSnapshot] = field(default_factory=list)
    status_message: str = ""
    is_loading: bool = False
    error_message: str = ""
    success_message: str = ""
