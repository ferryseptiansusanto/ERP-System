"""Active entity / branch / group context for the desktop session.

:class:`AppContext` is the canonical description of *where* the signed-in user
is working. :meth:`AppContext.to_scope` resolves it into an
:class:`~core.access_scope.AccessScope`, which is what logic classes use to
filter and stamp operational data.

The UI keeps the user's selection in ``AppMainState.active_location``; the
shell publishes that selection here through :data:`context_manager` whenever
the header context switcher changes, so logic code can ask for the active
context without importing the UI layer.

No database table is involved: the selected context lives for the duration of
the desktop session only.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Optional
from uuid import UUID

from core.access_scope import AccessScope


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
    #: True when the user asked for a consolidated view.
    is_consolidated: bool = False

    @classmethod
    def from_location(
        cls,
        location: Any,
        user_id: Optional[UUID] = None,
        group_id: Optional[UUID] = None,
    ) -> "AppContext":
        """Build a context from an ``AppMainState`` ``LocationOption``.

        ``location`` is read through ``getattr`` so this module never imports
        the UI layer. A ``None`` location yields a context without entity or
        branch, which :meth:`to_scope` turns into a deny-all scope.
        """
        if location is None:
            return cls(user_id=user_id, group_id=group_id)
        return cls(
            user_id=user_id,
            entity_id=getattr(location, "company_id", None),
            branch_id=getattr(location, "branch_id", None),
            group_id=group_id,
            is_consolidated=bool(getattr(location, "is_consolidated", False)),
        )

    @property
    def has_location(self) -> bool:
        """True when a concrete company or branch is selected."""
        return self.entity_id is not None or self.branch_id is not None

    def to_scope(self) -> AccessScope:
        """Resolve this context into the matching :class:`AccessScope`."""
        if self.branch_id is not None:
            return AccessScope.for_branch(self.entity_id, self.branch_id)
        if self.entity_id is not None:
            return AccessScope.for_company(self.entity_id)
        if self.is_consolidated:
            return AccessScope.for_all_companies()
        return AccessScope.deny_all()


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
        """Publish ``context`` as the active one."""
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

    def is_initialized(self) -> bool:
        """True once a context has been published."""
        return self._context is not None

    def clear(self) -> None:
        """Forget the active context (called on logout)."""
        self._context = None


#: Global instance importable from any logic module.
context_manager = ContextManager()
