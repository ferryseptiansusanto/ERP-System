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

Contract (``11-context-switching.md``):

* A missing context raises :class:`RuntimeError` — never fall back to an
  unrestricted scope.
* A user without access to the requested entity/branch/group raises
  :class:`ValueError`.
* Group mode is **read-only** (:meth:`AppContext.is_group_mode`).
* Every switch is written to ``audit_logs`` (:func:`record_context_switch`).

Two tables are involved: ``user_context_preferences`` remembers the last
location of a user between sessions, and ``audit_logs`` records the moves.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Dict, Optional
from uuid import UUID, uuid4

from core.access_scope import AccessScope
from core.database import get_db_session

if TYPE_CHECKING:  # pragma: no cover - typing only
    from sqlalchemy.orm import Session

    from core.permissions import EffectivePermissions

logger = logging.getLogger(__name__)

#: ``audit_logs.table_name`` used for context switches.
CONTEXT_AUDIT_TABLE = "user_context"
#: ``audit_logs.action`` used for context switches.
CONTEXT_AUDIT_ACTION = "SWITCH"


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



# ----------------------------------------------------------------------
# Resolution and switching
# ----------------------------------------------------------------------
def resolve_context(
    session: "Session",
    user_id: Optional[UUID],
    entity_id: Optional[UUID] = None,
    branch_id: Optional[UUID] = None,
    group_id: Optional[UUID] = None,
) -> AppContext:
    """Resolve and validate a context against the user's access rights.

    Args:
        session: Active SQLAlchemy session used to validate access.
        user_id: Signed-in user.
        entity_id: Requested legal entity (company).
        branch_id: Requested branch; it must belong to ``entity_id``.
        group_id: Requested reporting group (consolidation mode).

    Returns:
        The resolved context, including the effective permissions for the
        requested location.

    Raises:
        ValueError: When the user does not exist, is inactive, or has no
            access to the requested entity/branch/group.
    """
    from core.permissions import (
        resolve_permissions,
        user_can_access_branch,
        user_can_access_company,
        user_can_access_group,
    )
    from model.auth import User
    from model.company import Branch, Company

    if user_id is None:
        raise ValueError("Sesi pengguna tidak dikenal. Silakan login kembali.")

    user = session.get(User, user_id)
    if user is None or not getattr(user, "is_active", True):
        raise ValueError("Pengguna tidak ditemukan atau tidak aktif.")

    if entity_id is not None:
        if session.get(Company, entity_id) is None:
            raise ValueError("Perusahaan tidak ditemukan.")
        if not user_can_access_company(session, user.id, entity_id):
            raise ValueError("Anda tidak memiliki akses ke perusahaan tersebut.")

    if branch_id is not None:
        branch = session.get(Branch, branch_id)
        if branch is None:
            raise ValueError("Cabang tidak ditemukan.")
        if entity_id is not None and branch.company_id != entity_id:
            raise ValueError("Cabang tidak termasuk perusahaan aktif.")
        if not user_can_access_branch(session, user.id, branch_id):
            raise ValueError("Anda tidak memiliki akses ke cabang tersebut.")

    if group_id is not None:
        if not user_can_access_group(session, user.id, group_id):
            raise ValueError(
                "Anda tidak memiliki akses ke grup konsolidasi tersebut."
            )

    return AppContext(
        user_id=user.id,
        entity_id=entity_id,
        branch_id=branch_id,
        group_id=group_id,
        permissions=resolve_permissions(
            session, user.id, company_id=entity_id, branch_id=branch_id
        ),
    )


def record_context_switch(
    previous: Optional[AppContext],
    current: AppContext,
    session: Optional["Session"] = None,
    reason: str = "switch",
) -> None:
    """Write one ``audit_logs`` row describing a context switch.

    The audit is best-effort: a failure is logged but never raised, because
    switching the active location must keep working even when the audit table
    is unreachable. Called with ``session=None`` it opens (and commits) its own
    short-lived session.

    Args:
        previous: Context before the move (``None`` for the first one).
        current: Context that has just been published.
        session: Optional session to reuse; a new one is opened otherwise.
        reason: Why the context changed (``login``, ``location_change``, ...).
    """
    if _same_location(previous, current):
        return

    new_values = dict(current.audit_payload())
    new_values["reason"] = reason
    payload = {
        "table_name": CONTEXT_AUDIT_TABLE,
        "record_id": (
            current.entity_id
            or current.branch_id
            or current.group_id
            or current.user_id
            or uuid4()
        ),
        "action": CONTEXT_AUDIT_ACTION,
        "old_values": json.dumps(previous.audit_payload()) if previous else None,
        "new_values": json.dumps(new_values),
        "user_id": current.user_id,
    }
    try:
        if session is not None:
            _insert_audit_row(session, payload)
            return
        with get_db_session() as own_session:
            _insert_audit_row(own_session, payload)
    except Exception:  # pragma: no cover - audit must never break navigation
        logger.exception("Failed to record context switch in the audit log")


def _insert_audit_row(session: "Session", payload: Dict[str, Any]) -> None:
    """Insert the prepared ``AuditLog`` row (kept separate for testability)."""
    from model.auth import AuditLog

    session.add(AuditLog(**payload))


def activate_context(context: AppContext, reason: str = "switch") -> AppContext:
    """Publish ``context`` and audit the switch when the location changed."""
    previous = context_manager.peek()
    context_manager.set(context)
    record_context_switch(previous, context, reason=reason)
    return context


def switch_context(
    session: "Session",
    entity_id: Optional[UUID] = None,
    branch_id: Optional[UUID] = None,
    group_id: Optional[UUID] = None,
) -> AppContext:
    """Validate, publish, and audit a new context for the current user."""
    current = context_manager.get()
    context = resolve_context(
        session,
        current.user_id,
        entity_id=entity_id,
        branch_id=branch_id,
        group_id=group_id,
    )
    return activate_context(context)


def switch_to_entity(session: "Session", entity_id: UUID) -> AppContext:
    """Switch to a company-level context (all branches of that company)."""
    return switch_context(session, entity_id=entity_id)


def switch_to_branch(
    session: "Session", entity_id: Optional[UUID], branch_id: UUID
) -> AppContext:
    """Switch to a branch-level context (operational documents)."""
    return switch_context(session, entity_id=entity_id, branch_id=branch_id)


def switch_to_group(session: "Session", group_id: UUID) -> AppContext:
    """Switch to a reporting-group context (consolidation, read-only)."""
    return switch_context(session, group_id=group_id)


# ----------------------------------------------------------------------
# Saved preference (``user_context_preferences``)
# ----------------------------------------------------------------------
def load_saved_context(
    session: "Session", user_id: Optional[UUID]
) -> Optional[AppContext]:
    """Return the location this user selected last time (if any)."""
    if user_id is None:
        return None
    from model.context import UserContextPreference

    preference = (
        session.query(UserContextPreference)
        .filter(UserContextPreference.user_id == user_id)
        .first()
    )
    if preference is None:
        return None
    return AppContext(
        user_id=preference.user_id,
        entity_id=preference.entity_id,
        branch_id=preference.branch_id,
        group_id=preference.group_id,
        is_consolidated=preference.is_consolidated,
    )


def save_context_preference(session: "Session", context: AppContext) -> None:
    """Persist ``context`` as the user's default location for the next login."""
    if context.user_id is None:
        return
    from model.context import UserContextPreference

    preference = (
        session.query(UserContextPreference)
        .filter(UserContextPreference.user_id == context.user_id)
        .first()
    )
    if preference is None:
        preference = UserContextPreference(user_id=context.user_id)
        session.add(preference)
    preference.entity_id = context.entity_id
    preference.branch_id = context.branch_id
    preference.group_id = context.group_id
    preference.is_consolidated = context.is_consolidated


__all__ = [
    "AppContext",
    "CONTEXT_AUDIT_ACTION",
    "CONTEXT_AUDIT_TABLE",
    "ContextManager",
    "activate_context",
    "context_manager",
    "load_saved_context",
    "record_context_switch",
    "resolve_context",
    "save_context_preference",
    "switch_context",
    "switch_to_branch",
    "switch_to_entity",
    "switch_to_group",
]

