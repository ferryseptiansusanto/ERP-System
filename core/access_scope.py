"""Data scoping for operational modules.

The header context switcher produces an :class:`AccessScope` that every
operational module uses for two things:

1. **Filtering** — queries only return rows belonging to the active company or
   branch (see :func:`apply_scope`).
2. **Stamping** — new rows inherit ``company_id``/``branch_id`` from the active
   scope (see :meth:`AccessScope.stamp`), so records created here are never
   orphaned from a location.

Scoping is *opt-in per call site*: a module that was given no scope keeps the
legacy, unrestricted behaviour. The application always passes a real scope, so
this only affects scripts and tests that build a logic object directly.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, Optional
from uuid import UUID

from sqlalchemy import false, or_


@dataclass(frozen=True)
class AccessScope:
    """The location context used to filter and stamp operational data."""

    company_id: Optional[UUID] = None
    branch_id: Optional[UUID] = None
    # True when the user asked for a consolidated view (all branches of a
    # company, or all companies for a holding admin).
    is_consolidated: bool = False
    # True for the consolidation *group* mode (``AppContext.is_group_mode``):
    # every company is readable, but nothing may be written. Company-level
    # consolidated views keep this ``False`` so company master data stays
    # editable there.
    is_group_mode: bool = False
    # Explicit unrestricted flag: no filtering at all.
    is_unrestricted: bool = True

    # ------------------------------------------------------------------
    # Constructors
    # ------------------------------------------------------------------
    @classmethod
    def unresolved(cls) -> "AccessScope":
        """No scope was supplied: legacy unrestricted behaviour."""
        return cls(is_unrestricted=True)

    @classmethod
    def deny_all(cls) -> "AccessScope":
        """A scope that matches nothing (used when no location is available)."""
        return cls(is_unrestricted=False, is_consolidated=False)

    @classmethod
    def for_company(cls, company_id: UUID) -> "AccessScope":
        """All branches of one company."""
        return cls(
            company_id=company_id,
            branch_id=None,
            is_consolidated=True,
            is_unrestricted=False,
        )

    @classmethod
    def for_branch(cls, company_id: Optional[UUID], branch_id: UUID) -> "AccessScope":
        """A single branch."""
        return cls(
            company_id=company_id,
            branch_id=branch_id,
            is_consolidated=False,
            is_unrestricted=False,
        )

    @classmethod
    def for_all_companies(cls, is_group_mode: bool = True) -> "AccessScope":
        """Holding-level consolidated view across every company.

        This is the *group* mode view: it spans every legal entity, so the
        contract in ``11-context-switching.md`` makes it read-only. Pass
        ``is_group_mode=False`` only for a read-only report that must not be
        treated as the group context.
        """
        return cls(
            company_id=None,
            branch_id=None,
            is_consolidated=True,
            is_group_mode=is_group_mode,
            is_unrestricted=False,
        )

    # ------------------------------------------------------------------
    # Behaviour
    # ------------------------------------------------------------------
    @property
    def has_location(self) -> bool:
        """True when a concrete company or branch is selected."""
        return self.company_id is not None or self.branch_id is not None

    def apply(self, query: Any, model: Any) -> Any:
        """Return ``query`` filtered to this scope.

        ``model`` must expose ``company_id`` and ``branch_id`` (every
        :class:`~model.models.BranchScopedMixin` subclass does).
        """
        if self.is_unrestricted:
            return query
        if not self.has_location:
            # Consolidated group view keeps every company; anything else with
            # no location must match nothing rather than everything.
            return query if self.is_consolidated else query.filter(false())
        if self.company_id is not None:
            query = query.filter(model.company_id == self.company_id)
        if self.branch_id is not None:
            query = query.filter(model.branch_id == self.branch_id)
        return query

    def apply_with_shared(self, query: Any, model: Any) -> Any:
        """Filter to the active company *plus* company-less shared rows.

        Used by master data such as the chart of accounts, where a NULL
        ``company_id`` marks a template row every company may use.
        """
        if self.is_unrestricted:
            return query
        if not self.has_location:
            return query if self.is_consolidated else query.filter(false())
        if self.company_id is None:
            return query
        return query.filter(
            or_(model.company_id == self.company_id, model.company_id.is_(None))
        )

    def apply_company(self, query: Any, model: Any) -> Any:
        """Filter to the active company only, ignoring the branch dimension.

        Used by company-level master data whose rows always belong to exactly
        one company and carry no branch of their own (e.g. warehouses). It is
        the read counterpart of :meth:`stamp_company`.
        """
        if self.is_unrestricted:
            return query
        if self.company_id is None:
            # A consolidated group view keeps every company; anything else
            # without a company must match nothing rather than everything.
            return query if self.is_consolidated else query.filter(false())
        return query.filter(model.company_id == self.company_id)

    def stamp(self) -> Dict[str, Optional[UUID]]:
        """Return the ``company_id``/``branch_id`` values for a new row."""
        if self.is_unrestricted:
            return {}
        return {"company_id": self.company_id, "branch_id": self.branch_id}

    def require_branch(self, action: str = "menyimpan data") -> None:
        """Raise when a write needs a concrete branch but none is selected.

        Writing from a consolidated view would create documents that no branch
        can see, so the user is asked to pick a branch first.
        """
        if self.is_unrestricted or self.branch_id is not None:
            return
        raise ValueError(
            f"Pilih cabang aktif terlebih dahulu sebelum {action}."
        )

    def require_writable(self, action: str = "menyimpan data") -> None:
        """Raise when the scope is the read-only consolidation group mode.

        ``11-context-switching.md`` makes group mode read-only: it spans every
        company at once, so there is no single owner to stamp on a new row and
        no single company to accept an update. Every ``_mutate`` wrapper calls
        this before touching the database.
        """
        if self.is_unrestricted or not self.is_group_mode:
            return
        raise ValueError(
            "Mode grup hanya untuk melihat laporan konsolidasi. Pilih "
            f"perusahaan atau cabang aktif terlebih dahulu sebelum {action}."
        )

    def require_company(self, action: str = "menyimpan data") -> None:
        """Raise when a company-level write has no company selected."""
        if self.is_unrestricted or self.company_id is not None:
            return
        raise ValueError(
            f"Pilih perusahaan aktif terlebih dahulu sebelum {action}."
        )

    def stamp_company(self) -> Dict[str, Optional[UUID]]:
        """Return only ``company_id`` for company-level master data."""
        if self.is_unrestricted:
            return {}
        return {"company_id": self.company_id}

    def matches_company(self, company_id: Optional[UUID]) -> bool:
        """Return ``True`` when a company-level row belongs to this scope.

        Company-level master data (warehouses, chart of accounts) carries no
        branch, so :meth:`matches` cannot be used here: it would demand a
        branch match and reject every row.
        """
        if self.is_unrestricted:
            return True
        if self.company_id is None:
            return self.is_consolidated
        return company_id == self.company_id

    def matches_company_or_shared(self, company_id: Optional[UUID]) -> bool:
        """Return ``True`` when a company-level row is visible in this scope.

        Used by master data such as the chart of accounts, where a NULL
        ``company_id`` marks a template row every company may use. It is the
        in-memory counterpart of :meth:`apply_with_shared`.
        """
        if self.is_unrestricted or company_id is None:
            return True
        if self.company_id is None:
            return self.is_consolidated
        return company_id == self.company_id

    def matches(self, company_id: Optional[UUID], branch_id: Optional[UUID]) -> bool:
        """Return ``True`` when a row belongs to this scope (in-memory check)."""
        if self.is_unrestricted:
            return True
        if not self.has_location:
            return self.is_consolidated
        if self.company_id is not None and company_id != self.company_id:
            return False
        if self.branch_id is not None and branch_id != self.branch_id:
            return False
        return True


def scope_from_location(location: Any) -> AccessScope:
    """Build a scope from an ``AppMainState`` ``LocationOption``.

    Kept here (not in ``modules/app_main``) so logic modules can build a scope
    without importing the UI layer. The mapping itself lives in
    :meth:`core.context.AppContext.to_scope` so it is defined exactly once;
    ``core.context`` imports this module, hence the local import below.
    """
    from core.context import AppContext

    return AppContext.from_location(location).to_scope()
