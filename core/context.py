"""Active entity / branch / group context for the desktop session.

:class:`AppContext` is the canonical description of *where* the signed-in user
is working. :meth:`AppContext.to_scope` resolves it into an
:class:`~core.access_scope.AccessScope`, which is what logic classes use to
filter and stamp operational data.

The UI keeps the user's selection in ``AppMainState.active_location``; the
shell publishes that selection here through :data:`context_manager` whenever
the header context switcher changes, so logic code can ask for the active
context without importing the UI layer::

    scope = context_manager.get().to_scope()

This module is deliberately **pure**: no database access and no ``model`` or
``modules`` import (``10-architecture.md``, Import direction). Resolving and
validating a context, auditing a switch, and storing the saved preference all
need the persistence layer, so they live in
:mod:`modules.identity.context_service`.

Contract (``11-context-switching.md``):

* A missing context raises :class:`RuntimeError` — never fall back to an
  unrestricted scope.
* A user without access to the requested entity/branch/group raises
  :class:`ValueError`.
* Group mode is **read-only** (:meth:`AppContext.is_group_mode`).
* Every switch is written to ``audit_logs``.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Dict, Optional
from uuid import UUID

from core.access_scope import AccessScope

if TYPE_CHECKING:  # pragma: no cover - typing only
    from core.permissions import EffectivePermissions


@dataclass(frozen=True)
class AppContext:
    """Active context for the current user session."""

    user_id: Optional[UUID] = None
    #: Active legal entity (company).
    entity_id: Optional[UUID] = None
    #: Active branch (operational unit).
    branch_id: Optional[UUID] = None
    #: Active reporting group (consolidation views).
    group_id: Optional[UUID] = None
    #: Effective permissions resolved for this context.
    permissions: Optional["EffectivePermissions"] = None
    #: True when the user asked for a consolidated (all-branches) view.
    is_consolidated: bool = False

    # ------------------------------------------------------------------
    # Constructors
    # ------------------------------------------------------------------
    @classmethod
    def from_location(
        cls,
        location: Any,
        user_id: Optional[UUID] = None,
        group_id: Optional[UUID] = None,
        permissions: Optional["EffectivePermissions"] = None,
    ) -> "AppContext":
        """Build a context from an ``AppMainState`` ``LocationOption``.

        ``location`` is read through ``getattr`` so this module never imports
        the UI layer. A ``None`` location yields a context without entity or
        branch, which :meth:`to_scope` turns into a deny-all scope.
        """
        if location is None:
            return cls(
                user_id=user_id,
                group_id=group_id,
                permissions=permissions,
            )
        return cls(
            user_id=user_id,
            entity_id=getattr(location, "company_id", None),
            branch_id=getattr(location, "branch_id", None),
            group_id=group_id,
            permissions=permissions,
            is_consolidated=bool(getattr(location, "is_consolidated", False)),
        )

    # ------------------------------------------------------------------
    # Queries about the context
    # ------------------------------------------------------------------
    @property
    def has_location(self) -> bool:
        """True when a concrete company or branch is selected."""
        return self.entity_id is not None or self.branch_id is not None

    def is_group_mode(self) -> bool:
        """True for the read-only consolidation view across every company."""
        if self.entity_id is not None or self.branch_id is not None:
            return False
        return self.group_id is not None or self.is_consolidated

    def is_branch_mode(self) -> bool:
        """True when a concrete branch (operational unit) is active."""
        return self.branch_id is not None

    def can(self, code: str) -> bool:
        """Return ``True`` when the resolved permissions allow ``code``.

        Deny-by-default: a context without permissions allows nothing.
        """
        permissions = self.permissions
        return permissions is not None and permissions.allows(code)

    def to_scope(self) -> AccessScope:
        """Resolve this context into the matching :class:`AccessScope`."""
        if self.branch_id is not None:
            return AccessScope.for_branch(self.entity_id, self.branch_id)
        if self.entity_id is not None:
            return AccessScope.for_company(self.entity_id)
        if self.is_group_mode():
            return AccessScope.for_all_companies()
        return AccessScope.deny_all()

    # ------------------------------------------------------------------
    # Audit helpers
    # ------------------------------------------------------------------
    def describe(self) -> str:
        """Human readable label, e.g. ``entitas=…, cabang=…``."""
        if self.is_group_mode():
            return "Mode grup (konsolidasi)"
        parts = []
        if self.entity_id is not None:
            parts.append(f"entitas={self.entity_id}")
        if self.branch_id is not None:
            parts.append(f"cabang={self.branch_id}")
        return ", ".join(parts) if parts else "Tanpa lokasi"

    def audit_payload(self) -> Dict[str, Optional[str]]:
        """Serialisable snapshot stored in ``audit_logs``."""
        if self.is_group_mode():
            mode = "GROUP"
        elif self.is_branch_mode():
            mode = "BRANCH"
        elif self.entity_id is not None:
            mode = "ENTITY"
        else:
            mode = "NONE"
        return {
            "user_id": str(self.user_id) if self.user_id else None,
            "entity_id": str(self.entity_id) if self.entity_id else None,
            "branch_id": str(self.branch_id) if self.branch_id else None,
            "group_id": str(self.group_id) if self.group_id else None,
            "mode": mode,
        }


def _same_location(first: Optional[AppContext], second: AppContext) -> bool:
    """True when both contexts point at the same user/location/mode."""
    if first is None:
        return False
    return (
        first.user_id == second.user_id
        and first.entity_id == second.entity_id
        and first.branch_id == second.branch_id
        and first.group_id == second.group_id
        and first.is_consolidated == second.is_consolidated
    )


class ContextManager:
    """Process-wide holder of the active :class:`AppContext`.

    Follows the same singleton style as ``core.event_bus``. ``get()`` raises
    when no context has been published yet, so a logic class can never
    silently operate against an implicit "no context" scope.
    """

    _instance: "ContextManager | None" = None

    def __new__(cls) -> "ContextManager":
        if cls._instance is None:
            cls._instance = super().__new__(cls)
            cls._instance._context = None
        return cls._instance

    def set(self, context: AppContext) -> None:
        """Publish ``context`` as the active one (no side effects)."""
        self._context = context

    def get(self) -> AppContext:
        """Return the active context.

        Raises:
            RuntimeError: When no context has been set for this session.
        """
        if self._context is None:
            raise RuntimeError(
                "Context belum diinisialisasi. Pilih perusahaan/cabang lebih "
                "dulu sebelum menjalankan operasi data."
            )
        return self._context

    def peek(self) -> Optional[AppContext]:
        """Return the active context, or ``None`` before it is published."""
        return self._context

    def is_initialized(self) -> bool:
        """True once a context has been published."""
        return self._context is not None

    def clear(self) -> None:
        """Forget the active context (called on logout)."""
        self._context = None


#: Global instance importable from any logic module.
context_manager = ContextManager()


__all__ = [
    "AppContext",
    "ContextManager",
    "context_manager",
]
