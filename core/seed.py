from __future__ import annotations

import logging
from typing import Dict, Iterable, Set, Tuple

from sqlalchemy.orm import Session

from core.module_catalog import (
    build_code,
    permission_definitions,
)
from model.models import Permission, Role, RolePermission

logger = logging.getLogger(__name__)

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
            session.add(RolePermission(role_id=role.id, permission_id=permissions[code].id))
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

