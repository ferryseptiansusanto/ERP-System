"""Stateless permission queries for the identity domain.

Every number and flag the UI needs in order to decide what a user may do is
resolved here, from the ``users``/``roles``/``permissions`` tables and the
access tables (``user_company_access``, ``user_branch_access``,
``user_assignments``, ``user_assignments_branch``, ``user_assignments_role``,
``user_permission_overrides``).

Rules (unchanged from the former ``core.permissions`` implementation):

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

Everything here is a stateless query helper: the functions receive the
``Session`` as their first argument, never open, commit, or roll back one, and
the callers convert ORM objects to snapshots before the session closes. The
pure precedence algebra lives in :mod:`core.permissions`, because ``core`` may
not import ``model`` (``10-architecture.md``).

Besides the read-only resolution above, this module owns the idempotent
bootstrap of the permission catalog (formerly ``core/seed.py``): the default
roles, the catalog ``permissions`` rows, and the default role grants. Those
functions are stateless as well, share the caller's session, and never commit.
"""

from __future__ import annotations

import logging
from typing import Dict, Iterable, Optional, Set, Tuple
from uuid import UUID

from sqlalchemy.orm import Session

from core.module_catalog import build_code, permission_definitions
from core.permissions import EffectivePermissions, combine_permissions
from model.access import (
    UserAssignment,
    UserAssignmentBranch,
    UserAssignmentRole,
    UserBranchAccess,
    UserCompanyAccess,
    UserPermissionOverride,
)
from model.auth import Permission, Role, RolePermission, User
from model.base import PermissionEffect
from model.company import Branch, Company

logger = logging.getLogger(__name__)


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
    # scope-exempt: auth tables are global; access comes from the permission catalog.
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
    # scope-exempt: auth tables are global; access comes from the permission catalog.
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
    # scope-exempt: auth tables are global; access comes from the permission catalog.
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
    # scope-exempt: auth tables are global; access comes from the permission catalog.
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
    # scope-exempt: auth tables are global; access comes from the permission catalog.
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
    # scope-exempt: auth tables are global; access comes from the permission catalog.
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
    # scope-exempt: auth tables are global; access comes from the permission catalog.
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
    # scope-exempt: auth tables are global; access comes from the permission catalog.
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
    # scope-exempt: auth tables are global; access comes from the permission catalog.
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


# ----------------------------------------------------------------------
# Bootstrap: default roles, catalog permissions, default role grants
# ----------------------------------------------------------------------
# Default roles mirror the legacy example ("Admin", "Kasir", "Manager").
DEFAULT_ROLES: Tuple[Tuple[str, str, int, str], ...] = (
    ("admin", "Admin", 1, "GLOBAL"),
    ("kasir", "Kasir", 4, "BRANCH"),
    ("manager", "Manager", 3, "BRANCH"),
)

# Default permission grants per role code: ``module_id -> actions``.
# Roles are the ones created by :func:`seed_default_roles`; additional roles
# start without permissions and are configured from the Role & Permission UI.
DEFAULT_ROLE_GRANTS: Dict[str, Dict[str, Tuple[str, ...]]] = {
    "admin": {},  # empty = every catalog permission
    "manager": {
        "master_data_contact": ("view", "create", "update"),
        "master_data_product": ("view", "create", "update"),
        "master_data_uom": ("view", "create", "update"),
        "master_data_warehouse": ("view", "create", "update"),
        "inventory_stock_move": ("view", "create", "update"),
        "inventory_stock_opname": ("view", "create", "update"),
        "inventory_stock_card": ("view",),
        "purchasing_purchase_request": ("view", "create", "update"),
        "purchasing_purchase_order": ("view", "create", "update"),
        "purchasing_goods_receipt": ("view", "create", "update"),
        "purchasing_vendor_bill": ("view", "create", "update"),
        "sales_quotation": ("view", "create", "update"),
        "sales_sales_order": ("view", "create", "update"),
        "sales_delivery_order": ("view", "create", "update"),
        "sales_invoice": ("view", "create", "update"),
        "accounting_coa": ("view",),
        "accounting_journal": ("view",),
        "accounting_general_ledger": ("view",),
        "accounting_financial_report": ("view",),
    },
    "kasir": {
        "master_data_contact": ("view",),
        "master_data_product": ("view",),
        "inventory_stock_card": ("view",),
        "sales_quotation": ("view", "create", "update"),
        "sales_sales_order": ("view", "create", "update"),
        "sales_delivery_order": ("view",),
        "sales_invoice": ("view", "create"),
    },
}


def seed_default_roles(session: Session) -> None:
    """Insert the default roles when the roles table is still empty."""
    # scope-exempt: auth tables are global; access comes from the permission catalog.
    if session.query(Role).count() > 0:
        return
    for code, name, hierarchy_level, scope_type in DEFAULT_ROLES:
        session.add(
            Role(
                code=code,
                name=name,
                hierarchy_level=hierarchy_level,
                scope_type=scope_type,
            )
        )
    session.flush()


def seed_permissions(session: Session) -> None:
    """Synchronise the ``permissions`` table with the module catalog.

    Missing permissions are inserted; permissions that are no longer part of
    the catalog are left untouched so existing role grants keep working.
    """
    # scope-exempt: auth tables are global; access comes from the permission catalog.
    existing = {code for (code,) in session.query(Permission.code).all()}
    created = 0
    for definition in permission_definitions():
        if definition.code in existing:
            continue
        session.add(
            Permission(
                code=definition.code,
                module_name=definition.module_id,
                description=definition.description,
            )
        )
        created += 1
    if created:
        session.flush()
        logger.info("Seeded %s catalog permissions", created)


def seed_default_role_permissions(session: Session) -> None:
    """Grant the default permissions when no role has any grant yet.

    Runs once per database: if any role already holds a permission, the grants
    are considered configured and are never overwritten.
    """
    # scope-exempt: auth tables are global; access comes from the permission catalog.
    if session.query(RolePermission).count() > 0:
        return

    permissions = {p.code: p for p in session.query(Permission).all()}
    if not permissions:
        return

    roles = {role.code: role for role in session.query(Role).all()}
    created = 0
    for role_code, module_grants in DEFAULT_ROLE_GRANTS.items():
        role = roles.get(role_code)
        if role is None:
            continue
        for code in _granted_codes(module_grants, permissions):
            session.add(
                RolePermission(role_id=role.id, permission_id=permissions[code].id)
            )
            created += 1
    if created:
        logger.info("Seeded %s default role permissions", created)


def _granted_codes(
    module_grants: Dict[str, Tuple[str, ...]],
    permissions: Dict[str, Permission],
) -> Iterable[str]:
    """Resolve a ``module -> actions`` map into existing permission codes."""
    if not module_grants:
        # An empty map means "everything in the catalog".
        return list(permissions.keys())

    codes: Set[str] = set()
    for module_id, actions in module_grants.items():
        for action in actions:
            code = build_code(module_id, action)
            if code in permissions:
                codes.add(code)
    return sorted(codes)


__all__ = [
    "DEFAULT_ROLES",
    "DEFAULT_ROLE_GRANTS",
    "resolve_permissions",
    "seed_default_role_permissions",
    "seed_default_roles",
    "seed_permissions",
    "user_can_access_branch",
    "user_can_access_company",
    "user_can_access_group",
]
