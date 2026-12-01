"""Central permission resolver.

Every access decision in the application funnels through this module so the
rule set lives in exactly one place::

    effective = (role grants | direct ALLOW) - direct DENY

Rules:

* ``DENY_PRECEDENCE`` is ``True``: a direct ``DENY`` override always wins,
  even when a role grants the same permission.
* A direct ``ALLOW`` override grants a permission the roles do not provide.
* Roles come from two sources: the user's global role (``User.role_id``) and
  the roles attached to each company assignment (``UserAssignmentRole``).
  Assignment roles only apply to their own company, so the same user can hold
  different permissions per company.
* When ``company_id`` is supplied, the user must be a member of that company;
  otherwise the result is empty. This stops a role granted in company A from
  leaking into company B.
* An empty grant set means "no access" (deny by default). Enforcement layers
  must not treat an empty result as "unrestricted".
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import FrozenSet, Iterable, Optional, Set
from uuid import UUID

from sqlalchemy.orm import Session

from core.module_catalog import MODULES
from model.models import (
    Branch,
    Company,
    Permission,
    PermissionEffect,
    Role,
    RolePermission,
    User,
    UserAssignment,
    UserAssignmentRole,
    UserBranchAccess,
    UserCompanyAccess,
    UserPermissionOverride,
)

logger = logging.getLogger(__name__)

#: A direct DENY override beats every role grant.
DENY_PRECEDENCE = True


@dataclass(frozen=True)
class EffectivePermissions:
    """Resolved permission set for one user in one location context."""

    user_id: Optional[UUID] = None
    company_id: Optional[UUID] = None
    branch_id: Optional[UUID] = None
    is_superadmin: bool = False
    #: Level-1 GLOBAL role: administers every company without membership.
    is_holding_admin: bool = False
    granted: FrozenSet[str] = frozenset()
    denied: FrozenSet[str] = frozenset()
    role_codes: FrozenSet[str] = frozenset()

    def allows(self, code: str) -> bool:
        """Return ``True`` when ``code`` is granted for this context."""
        if self.is_superadmin:
            return True
        if DENY_PRECEDENCE and code in self.denied:
            return False
        return code in self.granted

    def allows_any(self, codes: Iterable[str]) -> bool:
        """Return ``True`` when at least one of ``codes`` is granted."""
        return any(self.allows(code) for code in codes)

    def allows_all(self, codes: Iterable[str]) -> bool:
        """Return ``True`` only when every code in ``codes`` is granted."""
        return all(self.allows(code) for code in codes)

    def allows_action(self, module_id: str, action: str) -> bool:
        """Convenience wrapper around :func:`core.module_catalog.build_code`."""
        return self.allows(f"{module_id}.{action}")

    def modules_with(self, action: str) -> Set[str]:
        """Return module ids where ``action`` is granted."""
        if self.is_superadmin:
            return {module.module_id for module in MODULES if action in module.actions}
        suffix = f".{action}"
        return {
            code[: -len(suffix)]
            for code in self.granted
            if code.endswith(suffix) and code not in self.denied
        }

    def __bool__(self) -> bool:
        """Truthy when the context can do anything at all."""
        return self.is_superadmin or bool(self.granted - self.denied)


def combine_permissions(
    role_codes: Iterable[str] = (),
    allow_codes: Iterable[str] = (),
    deny_codes: Iterable[str] = (),
    *,
    is_superadmin: bool = False,
    user_id: Optional[UUID] = None,
    company_id: Optional[UUID] = None,
    branch_id: Optional[UUID] = None,
) -> EffectivePermissions:
    """Merge role grants with direct overrides (pure, no database access).

    Kept separate from :func:`resolve_permissions` so the precedence rules can
    be tested without a session.
    """
    role_set = frozenset(code for code in role_codes if code)
    allow_set = frozenset(code for code in allow_codes if code)
    deny_set = frozenset(code for code in deny_codes if code)

    base = role_set | allow_set
    granted = frozenset(base - deny_set) if DENY_PRECEDENCE else base

    return EffectivePermissions(
        user_id=user_id,
        company_id=company_id,
        branch_id=branch_id,
        is_superadmin=is_superadmin,
        granted=granted,
        denied=deny_set,
        role_codes=role_set,
    )


def resolve_permissions(
    session: Session,
    user_id: Optional[UUID],
    company_id: Optional[UUID] = None,
    branch_id: Optional[UUID] = None,
) -> EffectivePermissions:
    """Resolve the effective permissions of ``user_id``.

    Args:
        session: Active SQLAlchemy session.
        user_id: User to resolve; ``None`` yields an empty (deny-all) result.
        company_id: Optional company context. When given, only assignment
            roles for that company apply and membership is required.
        branch_id: Optional branch context, carried into the result for
            downstream data scoping. Branch membership does not widen grants.

    Returns:
        The resolved :class:`EffectivePermissions`.
    """
    empty = EffectivePermissions(
        user_id=user_id, company_id=company_id, branch_id=branch_id
    )
    if user_id is None:
        return empty

    user = session.get(User, user_id)
    if user is None:
        logger.warning("Permission resolution for unknown user %s", user_id)
        return empty

    if not getattr(user, "is_active", True):
        return empty

    if user.is_superadmin or user.is_superuser:
        return EffectivePermissions(
            user_id=user.id,
            company_id=company_id,
            branch_id=branch_id,
            is_superadmin=True,
        )

    if company_id is not None and not _is_company_member(session, user.id, company_id):
        # A holding-level admin (level 1, GLOBAL scope) administers every
        # company, so membership does not apply to them.
        if not _is_holding_admin(session, user):
            logger.info(
                "User %s is not a member of company %s; permissions denied",
                user.id,
                company_id,
            )
            return empty

    # Holding admins operate across companies, so their assignment roles are
    # not narrowed to the active company.
    is_holding = _is_holding_admin(session, user)
    role_ids = _role_ids(session, user, None if is_holding else company_id)
    role_codes = _role_permission_codes(session, role_ids)
    allow_codes, deny_codes = _override_codes(session, user.id)

    result = combine_permissions(
        role_codes,
        allow_codes,
        deny_codes,
        is_superadmin=False,
        user_id=user.id,
        company_id=company_id,
        branch_id=branch_id,
    )
    if is_holding:
        # Keep every other field; only flag the holding scope.
        result = EffectivePermissions(
            user_id=result.user_id,
            company_id=result.company_id,
            branch_id=result.branch_id,
            is_superadmin=result.is_superadmin,
            is_holding_admin=True,
            granted=result.granted,
            denied=result.denied,
            role_codes=result.role_codes,
        )
    return result


def user_can_access_company(
    session: Session, user_id: Optional[UUID], company_id: Optional[UUID]
) -> bool:
    """Return ``True`` when ``user_id`` may work inside ``company_id``.

    Used by ``core.context.resolve_context`` to reject a context switch the
    user has no right to make. Superadmins and holding admins span every
    company; everybody else needs a membership row.
    """
    if user_id is None or company_id is None:
        return False
    user = session.get(User, user_id)
    if user is None or not getattr(user, "is_active", True):
        return False
    if user.is_superadmin or user.is_superuser or _is_holding_admin(session, user):
        return True
    return _is_company_member(session, user.id, company_id)


def user_can_access_branch(
    session: Session, user_id: Optional[UUID], branch_id: Optional[UUID]
) -> bool:
    """Return ``True`` when ``user_id`` may work inside ``branch_id``.

    Branch access requires company membership plus one of: an explicit
    ``UserBranchAccess`` row, company-wide access, an assignment that lists the
    branch, or an assignment flagged ``is_all_branches``.
    """
    if user_id is None or branch_id is None:
        return False
    branch = session.get(Branch, branch_id)
    if branch is None:
        return False
    if not user_can_access_company(session, user_id, branch.company_id):
        return False
    user = session.get(User, user_id)
    if user is not None and (
        user.is_superadmin or user.is_superuser or _is_holding_admin(session, user)
    ):
        return True
    if session.query(UserBranchAccess.id).filter(
        UserBranchAccess.user_id == user_id,
        UserBranchAccess.branch_id == branch_id,
    ).first():
        return True
    if session.query(UserCompanyAccess.id).filter(
        UserCompanyAccess.user_id == user_id,
        UserCompanyAccess.company_id == branch.company_id,
    ).first():
        return True
    if (
        session.query(UserAssignmentBranch.id)
        .join(UserAssignment, UserAssignment.id == UserAssignmentBranch.assignment_id)
        .filter(
            UserAssignment.user_id == user_id,
            UserAssignmentBranch.branch_id == branch_id,
        )
        .first()
    ):
        return True
    return (
        session.query(UserAssignment.id)
        .filter(
            UserAssignment.user_id == user_id,
            UserAssignment.company_id == branch.company_id,
            UserAssignment.is_all_branches.is_(True),
        )
        .first()
        is not None
    )


def user_can_access_group(
    session: Session, user_id: Optional[UUID], group_id: Optional[UUID]
) -> bool:
    """Return ``True`` when ``user_id`` may switch to a reporting group.

    Reporting-group membership arrives with the group domain (Tahap 4), so
    until then only a superadmin or holding admin may select a group. That
    keeps a regular user from widening his scope by guessing an id.
    """
    if user_id is None or group_id is None:
        return False
    user = session.get(User, user_id)
    if user is None or not getattr(user, "is_active", True):
        return False
    return user.is_superadmin or user.is_superuser or _is_holding_admin(session, user)


def _role_ids(
    session: Session, user: User, company_id: Optional[UUID]
) -> Set[UUID]:
    """Collect the global role plus the roles of the matching assignments.

    Inactive roles are skipped so deactivating a role in the UI immediately
    removes the permissions it granted.
    """
    active_roles = session.query(Role.id).filter(Role.is_active.is_(True))

    role_ids: Set[UUID] = set()
    if user.role_id is not None:
        role_ids.add(user.role_id)

    query = (
        session.query(UserAssignmentRole.role_id)
        .join(UserAssignment, UserAssignment.id == UserAssignmentRole.assignment_id)
        .filter(UserAssignment.user_id == user.id)
    )
    if company_id is not None:
        query = query.filter(UserAssignment.company_id == company_id)
    role_ids.update(role_id for (role_id,) in query.all())

    active_ids = {role_id for (role_id,) in active_roles.all()}
    return role_ids & active_ids


def _role_permission_codes(session: Session, role_ids: Set[UUID]) -> Set[str]:
    """Return every permission code granted by ``role_ids``."""
    if not role_ids:
        return set()
    rows = (
        session.query(Permission.code)
        .join(RolePermission, RolePermission.permission_id == Permission.id)
        .filter(RolePermission.role_id.in_(role_ids))
        .all()
    )
    return {code for (code,) in rows}


def _override_codes(session: Session, user_id: UUID) -> tuple[Set[str], Set[str]]:
    """Split the user's direct overrides into ``(allow, deny)`` code sets."""
    rows = (
        session.query(Permission.code, UserPermissionOverride.effect)
        .join(Permission, Permission.id == UserPermissionOverride.permission_id)
        .filter(UserPermissionOverride.user_id == user_id)
        .all()
    )
    allow: Set[str] = set()
    deny: Set[str] = set()
    for code, effect in rows:
        if effect is PermissionEffect.DENY or effect == PermissionEffect.DENY:
            deny.add(code)
        elif effect is PermissionEffect.ALLOW or effect == PermissionEffect.ALLOW:
            allow.add(code)
    return allow, deny


def _is_holding_admin(session: Session, user: User) -> bool:
    """True for level-1 GLOBAL roles: holding admins span every company."""
    if user.is_superadmin or user.is_superuser:
        return True
    if user.role_id is None:
        return False
    row = (
        session.query(Role.hierarchy_level, Role.scope_type)
        .filter(Role.id == user.role_id, Role.is_active.is_(True))
        .first()
    )
    if row is None:
        return False
    return row[0] == 1 and row[1] == "GLOBAL"


def _is_company_member(session: Session, user_id: UUID, company_id: UUID) -> bool:
    """Return ``True`` when the user is linked to ``company_id`` somewhere."""
    if session.get(Company, company_id) is None:
        return False
    if session.query(UserAssignment.id).filter(
        UserAssignment.user_id == user_id,
        UserAssignment.company_id == company_id,
    ).first():
        return True
    if session.query(UserCompanyAccess.id).filter(
        UserCompanyAccess.user_id == user_id,
        UserCompanyAccess.company_id == company_id,
    ).first():
        return True
    return (
        session.query(UserBranchAccess.id)
        .join(Branch, UserBranchAccess.branch_id == Branch.id)
        .filter(
            UserBranchAccess.user_id == user_id,
            Branch.company_id == company_id,
        )
        .first()
        is not None
    )
