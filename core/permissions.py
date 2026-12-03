"""Pure permission algebra: role grants, direct overrides, deny precedence.

This module deliberately holds **no database access** and imports nothing from
``model``: ``core`` must stay independent of the persistence layer
(``10-architecture.md``, Import direction). It only merges permission codes
that were already resolved, so the precedence rules can be reused and unit
tested by any layer::

    effective = (role grants | direct ALLOW) - direct DENY

Rules:

* ``DENY_PRECEDENCE`` is ``True``: a direct ``DENY`` override always wins,
  even when a role grants the same permission.
* A direct ``ALLOW`` override grants a permission the roles do not provide.
* An empty grant set means "no access" (deny by default). Enforcement layers
  must not treat an empty result as "unrestricted".

Resolving those codes for a concrete user needs the database (roles, company
assignments, per-company membership, holding admin) and therefore lives in the
stateless service :mod:`modules.identity.identity_service`.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import FrozenSet, Iterable, Optional, Set
from uuid import UUID

from core.module_catalog import MODULES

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
        """Convenience wrapper: build ``module.action`` and decide it."""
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

    Kept separate from
    :func:`modules.identity.identity_service.resolve_permissions` so the
    precedence rules can be tested without connecting to the database.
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


__all__ = ["DENY_PRECEDENCE", "EffectivePermissions", "combine_permissions"]
