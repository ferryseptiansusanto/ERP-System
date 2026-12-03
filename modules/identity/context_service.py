"""Database-backed half of the active context: resolve, switch, and audit.

:mod:`core.context` keeps the pure part (:class:`AppContext`,
:class:`ContextManager`, the published ``context_manager``). Everything that
needs the persistence layer lives here, so ``core`` never imports ``model`` or
``modules`` (``10-architecture.md``, Import direction):

* :func:`resolve_context` validates a requested entity/branch/group against the
  user's access rows and resolves the effective permissions,
* :func:`record_context_switch` writes one ``audit_logs`` row per real move,
* :func:`activate_context` / :func:`switch_context` / ``switch_to_*`` publish
  the new context and audit it,
* :func:`load_saved_context` / :func:`save_context_preference` handle the
  ``user_context_preferences`` table.

Contract (``11-context-switching.md``) that must not change:

* A missing context raises ``RuntimeError`` — never an unrestricted fallback
  (that lives in :meth:`core.context.ContextManager.get`).
* A user without access to the requested entity/branch/group raises
  :class:`ValueError`.
* Group mode stays read-only; the write gate is enforced by ``AccessScope``.
* Every switch is recorded in ``audit_logs``.

Every function receives the ``Session`` from the caller, never opens a second
one for its own query work, and never commits or rolls back. The only
exception is the audit helper: called with ``session=None`` it opens one short
session, because a failed audit must never break navigation.
"""

from __future__ import annotations

import json
import logging
from typing import Any, Dict, Optional
from uuid import UUID, uuid4

from sqlalchemy.orm import Session

from core.context import AppContext, _same_location, context_manager
from core.database import get_db_session
from model.auth import AuditLog, User
from model.company import Branch, Company
from model.context import UserContextPreference
from modules.identity.identity_service import (
    resolve_permissions,
    user_can_access_branch,
    user_can_access_company,
    user_can_access_group,
)

logger = logging.getLogger(__name__)

#: ``audit_logs.table_name`` used for context switches.
CONTEXT_AUDIT_TABLE = "user_context"
#: ``audit_logs.action`` used for context switches.
CONTEXT_AUDIT_ACTION = "SWITCH"


def resolve_context(
    session: Session,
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
    # scope-exempt: per-user access rows are global; the target ids are validated
    # here (_is_company_member / holding admin), not taken as a query scope.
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
    session: Optional[Session] = None,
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


def _insert_audit_row(session: Session, payload: Dict[str, Any]) -> None:
    """Insert the prepared ``AuditLog`` row (kept separate for testability)."""
    session.add(AuditLog(**payload))


def activate_context(context: AppContext, reason: str = "switch") -> AppContext:
    """Publish ``context`` and audit the switch when the location changed."""
    previous = context_manager.peek()
    context_manager.set(context)
    record_context_switch(previous, context, reason=reason)
    return context


def switch_context(
    session: Session,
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


def switch_to_entity(session: Session, entity_id: UUID) -> AppContext:
    """Switch to a company-level context (all branches of that company)."""
    return switch_context(session, entity_id=entity_id)


def switch_to_branch(
    session: Session, entity_id: Optional[UUID], branch_id: UUID
) -> AppContext:
    """Switch to a branch-level context (operational documents)."""
    return switch_context(session, entity_id=entity_id, branch_id=branch_id)


def switch_to_group(session: Session, group_id: UUID) -> AppContext:
    """Switch to a reporting-group context (consolidation, read-only)."""
    return switch_context(session, group_id=group_id)


def load_saved_context(
    session: Session, user_id: Optional[UUID]
) -> Optional[AppContext]:
    """Return the location this user selected last time (if any)."""
    # scope-exempt: user_context_preferences is keyed by user, not by company.
    if user_id is None:
        return None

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


def save_context_preference(session: Session, context: AppContext) -> None:
    """Persist ``context`` as the user's default location for the next login."""
    # scope-exempt: user_context_preferences is keyed by user, not by company.
    if context.user_id is None:
        return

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
    "CONTEXT_AUDIT_ACTION",
    "CONTEXT_AUDIT_TABLE",
    "activate_context",
    "load_saved_context",
    "record_context_switch",
    "resolve_context",
    "save_context_preference",
    "switch_context",
    "switch_to_branch",
    "switch_to_entity",
    "switch_to_group",
]
