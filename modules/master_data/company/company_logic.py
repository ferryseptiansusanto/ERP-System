from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Callable, List, Optional, TypedDict
from uuid import UUID

from sqlalchemy import or_
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from core.base_logic import BaseLogic
from core.context import context_manager
from core.database import get_db_session
from model.models import (
    Branch,
    Company,
    UserAssignment,
    UserAssignmentBranch,
    UserBranchAccess,
    UserCompanyAccess,
)
from modules.master_data.company.company_state import (
    BranchSnapshot,
    CompanySnapshot,
    CompanyState,
)

if TYPE_CHECKING:
    from core.permissions import EffectivePermissions

logger = logging.getLogger(__name__)


class CompanyValues(TypedDict):
    code: str
    name: str
    tax_id: Optional[str]
    address: Optional[str]
    phone: Optional[str]
    email: Optional[str]
    currency_code: str


class CompanyLogic(BaseLogic):
    """Business logic and data access for company records.

    ``company_id`` parameters here identify the *record being administered*
    (the company register itself), not the active context: they are always
    re-validated with :meth:`_get_accessible_company` /
    :meth:`_require_company_management`. Operational modules must never accept
    a company id from the form — they get their scope from ``context_manager``.
    """

    module_id = "master_data_company"

    def __init__(
        self,
        state: CompanyState,
        on_change: Callable[[], None],
        user_id: Optional[UUID],
        is_global_admin: bool,
        permissions: Optional["EffectivePermissions"] = None,
    ) -> None:
        super().__init__(state, on_change, permissions=permissions)
        self.user_id = user_id
        # Prefer the resolver's verdict (session-accurate); fall back to
        # inspecting the user object for direct/test construction.
        if permissions is not None:
            self.is_global_admin = bool(
                permissions.is_superadmin or permissions.is_holding_admin
            )
        else:
            self.is_global_admin = is_global_admin

    def refresh(self) -> None:
        """Load only the companies and branches available to the signed-in user."""
        self.state.is_loading = True
        self._notify()
        try:
            with get_db_session() as session:
                self.state.accessible_companies = self._load_companies(
                    session, search_query=""
                )
                self.state.companies = self._load_companies(
                    session, search_query=self.state.search_query
                )
                company_ids = {
                    company.id for company in self.state.accessible_companies
                }
                if self.state.selected_company_id not in company_ids:
                    self.state.selected_company_id = self._default_company_id(
                        session, company_ids
                    )
                # Both the assignment scope and the permission set must allow
                # the action, so a location right alone cannot grant writes.
                self.state.can_create_company = self.is_global_admin and self.can(
                    "create"
                )
                self.state.can_delete_company = self.is_global_admin and self.can(
                    "delete"
                )
                self.state.can_manage_selected_company = (
                    self.state.selected_company_id is not None
                    and self.can("update")
                    and self._has_company_access(
                        session, self.state.selected_company_id
                    )
                )
                self.state.branches = self._load_branches(
                    session, self.state.selected_company_id
                )
        except SQLAlchemyError:
            logger.exception("Failed to load company and branch data")
            self.state.error_message = "Gagal memuat data perusahaan dan cabang."
        finally:
            self.state.is_loading = False
        self._notify()

    def set_search(self, query: str) -> None:
        """Update the company search filter."""
        self.state.search_query = (query or "").strip()
        self.refresh()

    def select_company(self, company_id: Optional[UUID]) -> None:
        """Select an accessible company for branch management."""
        self.state.error_message = ""
        try:
            with get_db_session() as session:
                if company_id is not None:
                    self._get_accessible_company(session, company_id)
                self.state.selected_company_id = company_id
        except ValueError as exc:
            self.state.error_message = str(exc)
            logger.warning("Company context selection rejected: %s", exc)
        self.refresh()

    def create_company(
        self,
        code: str,
        name: str,
        tax_id: str,
        address: str,
        phone: str,
        email: str,
        currency_code: str,
        is_active: bool,
    ) -> None:
        values = self._clean_values(
            code, name, tax_id, address, phone, email, currency_code
        )

        def mutate(session: Session) -> None:
            self._require("create")
            self._require_global_admin()
            self._validate_required(
                values["code"], values["name"], values["currency_code"]
            )
            self._ensure_unique(session, values["code"], values["tax_id"])
            session.add(
                Company(
                    **values,
                    is_active=is_active,
                )
            )

        self._mutate(mutate, f"Perusahaan '{values['name']}' berhasil ditambahkan.")

    def update_company(
        self,
        company_id: Optional[UUID],
        code: str,
        name: str,
        tax_id: str,
        address: str,
        phone: str,
        email: str,
        currency_code: str,
        is_active: bool,
    ) -> None:
        values = self._clean_values(
            code, name, tax_id, address, phone, email, currency_code
        )

        def mutate(session: Session) -> None:
            self._require("update")
            company = self._get_accessible_company(session, company_id)
            self._require_company_management(session, company.id)
            self._validate_required(
                values["code"], values["name"], values["currency_code"]
            )
            self._ensure_unique(
                session,
                values["code"],
                values["tax_id"],
                exclude_id=company.id,
            )
            for key, value in values.items():
                setattr(company, key, value)
            company.is_active = is_active

        self._mutate(mutate, "Data perusahaan berhasil diperbarui.")

    def delete_company(self, company_id: UUID) -> None:
        def mutate(session: Session) -> None:
            self._require("delete")
            self._require_global_admin()
            session.delete(self._get_accessible_company(session, company_id))

        self._mutate(mutate, "Perusahaan berhasil dihapus.")

    def create_branch(
        self,
        code: str,
        name: str,
        is_active: bool,
    ) -> None:
        code = (code or "").strip()
        name = (name or "").strip()
        company_id = self.state.selected_company_id

        def mutate(session: Session) -> None:
            self._require("create")
            if company_id is None:
                raise ValueError("Pilih perusahaan terlebih dahulu.")
            self._require_company_management(session, company_id)
            if not code or not name:
                raise ValueError("Kode dan nama cabang wajib diisi.")
            duplicate = (
                session.query(Branch)
                .filter(Branch.company_id == company_id, Branch.code == code)
                .first()
            )
            if duplicate:
                raise ValueError(
                    f"Kode cabang '{code}' sudah digunakan di perusahaan ini."
                )
            session.add(
                Branch(
                    company_id=company_id,
                    code=code,
                    name=name,
                    is_active=is_active,
                )
            )

        self._mutate(mutate, f"Cabang '{name}' berhasil ditambahkan.")

    def update_branch(
        self,
        branch_id: Optional[UUID],
        code: str,
        name: str,
        is_active: bool,
    ) -> None:
        code = (code or "").strip()
        name = (name or "").strip()

        def mutate(session: Session) -> None:
            self._require("update")
            branch = self._get_branch(session, branch_id)
            self._require_company_management(session, branch.company_id)
            if not code or not name:
                raise ValueError("Kode dan nama cabang wajib diisi.")
            duplicate = (
                session.query(Branch)
                .filter(
                    Branch.company_id == branch.company_id,
                    Branch.code == code,
                    Branch.id != branch.id,
                )
                .first()
            )
            if duplicate:
                raise ValueError(
                    f"Kode cabang '{code}' sudah digunakan di perusahaan ini."
                )
            branch.code = code
            branch.name = name
            branch.is_active = is_active

        self._mutate(mutate, "Data cabang berhasil diperbarui.")

    def delete_branch(self, branch_id: UUID) -> None:
        def mutate(session: Session) -> None:
            self._require("delete")
            branch = self._get_branch(session, branch_id)
            self._require_company_management(session, branch.company_id)
            session.delete(branch)

        self._mutate(mutate, "Cabang berhasil dihapus.")

    def _load_companies(
        self, session: Session, search_query: str
    ) -> List[CompanySnapshot]:
        query = session.query(Company)
        if not self.is_global_admin:
            company_access_ids = (
                session.query(UserCompanyAccess.company_id)
                .filter(UserCompanyAccess.user_id == self.user_id)
            )
            branch_access_company_ids = (
                session.query(Branch.company_id)
                .join(UserBranchAccess, UserBranchAccess.branch_id == Branch.id)
                .filter(UserBranchAccess.user_id == self.user_id)
            )
            assigned_company_ids = session.query(UserAssignment.company_id).filter(
                UserAssignment.user_id == self.user_id
            )
            assigned_branch_company_ids = (
                session.query(UserAssignmentBranch.company_id)
                .join(
                    UserAssignment,
                    UserAssignment.id == UserAssignmentBranch.assignment_id,
                )
                .filter(UserAssignment.user_id == self.user_id)
            )
            query = query.filter(
                or_(
                    Company.id.in_(company_access_ids),
                    Company.id.in_(branch_access_company_ids),
                    Company.id.in_(assigned_company_ids),
                    Company.id.in_(assigned_branch_company_ids),
                )
            )
        search = search_query
        if search:
            like = f"%{search}%"
            query = query.filter(
                or_(
                    Company.code.ilike(like),
                    Company.name.ilike(like),
                    Company.tax_id.ilike(like),
                    Company.email.ilike(like),
                )
            )
        return [
            self._to_snapshot(
                company,
                can_manage=(
                    self.can("update")
                    and (
                        self.is_global_admin
                        or self._has_company_access(session, company.id)
                    )
                ),
            )
            for company in query.order_by(Company.name).all()
        ]

    def _load_branches(
        self, session: Session, company_id: Optional[UUID]
    ) -> List[BranchSnapshot]:
        if company_id is None:
            return []
        query = session.query(Branch).filter(Branch.company_id == company_id)
        if not self.is_global_admin and not self._has_company_access(
            session, company_id
        ):
            branch_ids = (
                session.query(UserBranchAccess.branch_id)
                .filter(
                    UserBranchAccess.user_id == self.user_id,
                    UserBranchAccess.branch_id == Branch.id,
                )
            )
            assignment_branch_ids = (
                session.query(UserAssignmentBranch.branch_id)
                .join(
                    UserAssignment,
                    UserAssignment.id == UserAssignmentBranch.assignment_id,
                )
                .filter(
                    UserAssignment.user_id == self.user_id,
                    UserAssignmentBranch.branch_id == Branch.id,
                )
            )
            query = query.filter(
                or_(Branch.id.in_(branch_ids), Branch.id.in_(assignment_branch_ids))
            )
        return [
            BranchSnapshot(
                id=branch.id,
                company_id=branch.company_id,
                code=branch.code,
                name=branch.name,
                is_active=branch.is_active,
                can_manage=(
                    self.can("update")
                    and (
                        self.is_global_admin
                        or self._has_company_access(session, branch.company_id)
                    )
                ),
            )
            for branch in query.order_by(Branch.name).all()
        ]

    def _default_company_id(
        self, session: Session, accessible_company_ids: set[UUID]
    ) -> Optional[UUID]:
        if not accessible_company_ids:
            return None
        # Follow the header context switcher first: the company the user is
        # working in is the natural default for branch management. The context
        # is published by the shell, never typed into a form.
        context = context_manager.peek()
        if context is not None and context.entity_id in accessible_company_ids:
            return context.entity_id
        if self.is_global_admin:
            return (
                session.query(Company.id)
                .filter(Company.id.in_(accessible_company_ids))
                .order_by(Company.name)
                .first()[0]
            )
        if self.user_id is None:
            return None
        default_company = (
            session.query(UserCompanyAccess.company_id)
            .filter(
                UserCompanyAccess.user_id == self.user_id,
                UserCompanyAccess.is_default.is_(True),
                UserCompanyAccess.company_id.in_(accessible_company_ids),
            )
            .first()
        )
        if default_company:
            return default_company[0]
        assignment_default = (
            session.query(UserAssignment.company_id)
            .filter(
                UserAssignment.user_id == self.user_id,
                UserAssignment.is_default.is_(True),
                UserAssignment.company_id.in_(accessible_company_ids),
            )
            .first()
        )
        if assignment_default:
            return assignment_default[0]
        default_branch_company = (
            session.query(Branch.company_id)
            .join(UserBranchAccess, UserBranchAccess.branch_id == Branch.id)
            .filter(
                UserBranchAccess.user_id == self.user_id,
                UserBranchAccess.is_default.is_(True),
                Branch.company_id.in_(accessible_company_ids),
            )
            .first()
        )
        if default_branch_company:
            return default_branch_company[0]
        return (
            session.query(Company.id)
            .filter(Company.id.in_(accessible_company_ids))
            .order_by(Company.name)
            .first()[0]
        )

    @staticmethod
    def _clean_values(
        code: str,
        name: str,
        tax_id: str,
        address: str,
        phone: str,
        email: str,
        currency_code: str,
    ) -> CompanyValues:
        return {
            "code": (code or "").strip(),
            "name": (name or "").strip(),
            "tax_id": (tax_id or "").strip() or None,
            "address": (address or "").strip() or None,
            "phone": (phone or "").strip() or None,
            "email": (email or "").strip() or None,
            "currency_code": (currency_code or "").strip().upper(),
        }

    @staticmethod
    def _validate_required(code: str, name: str, currency_code: str) -> None:
        if not code or not name or not currency_code:
            raise ValueError("Kode, nama, dan mata uang perusahaan wajib diisi.")

    @staticmethod
    def _ensure_unique(
        session: Session,
        code: str,
        tax_id: Optional[str],
        exclude_id: Optional[UUID] = None,
    ) -> None:
        query = session.query(Company).filter(Company.code == code)
        if exclude_id is not None:
            query = query.filter(Company.id != exclude_id)
        if query.first():
            raise ValueError(f"Kode perusahaan '{code}' sudah digunakan.")

        if tax_id:
            tax_query = session.query(Company).filter(Company.tax_id == tax_id)
            if exclude_id is not None:
                tax_query = tax_query.filter(Company.id != exclude_id)
            if tax_query.first():
                raise ValueError(f"NPWP '{tax_id}' sudah digunakan.")

    def _get_accessible_company(
        self, session: Session, company_id: Optional[UUID]
    ) -> Company:
        if company_id is None:
            raise ValueError("Perusahaan tidak valid.")
        company = session.get(Company, company_id)
        if company is None:
            raise ValueError("Perusahaan tidak ditemukan.")
        if not self.is_global_admin and not self._has_company_or_branch_access(
            session, company_id
        ):
            raise ValueError("Anda tidak memiliki akses ke perusahaan ini.")
        return company

    def _get_branch(self, session: Session, branch_id: Optional[UUID]) -> Branch:
        if branch_id is None:
            raise ValueError("Cabang tidak valid.")
        branch = session.get(Branch, branch_id)
        if branch is None:
            raise ValueError("Cabang tidak ditemukan.")
        company = self._get_accessible_company(session, branch.company_id)
        self._require_company_management(session, company.id)
        if self.state.selected_company_id != company.id:
            raise ValueError("Cabang bukan bagian dari perusahaan yang sedang dipilih.")
        return branch

    def _has_company_access(self, session: Session, company_id: UUID) -> bool:
        if self.is_global_admin or self.user_id is None:
            return self.is_global_admin
        return (
            session.query(UserCompanyAccess.id)
            .filter(
                UserCompanyAccess.user_id == self.user_id,
                UserCompanyAccess.company_id == company_id,
            )
            .first()
            is not None
            or session.query(UserAssignment.id)
            .filter(
                UserAssignment.user_id == self.user_id,
                UserAssignment.company_id == company_id,
                UserAssignment.is_all_branches.is_(True),
            )
            .first()
            is not None
        )

    def _has_company_or_branch_access(
        self, session: Session, company_id: UUID
    ) -> bool:
        if self._has_company_access(session, company_id):
            return True
        if self.user_id is None:
            return False
        return (
            session.query(UserBranchAccess.id)
            .join(Branch, UserBranchAccess.branch_id == Branch.id)
            .filter(
                UserBranchAccess.user_id == self.user_id,
                Branch.company_id == company_id,
            )
            .first()
            is not None
            or session.query(UserAssignmentBranch.id)
            .join(
                UserAssignment,
                UserAssignment.id == UserAssignmentBranch.assignment_id,
            )
            .filter(
                UserAssignment.user_id == self.user_id,
                UserAssignmentBranch.company_id == company_id,
            )
            .first()
            is not None
        )

    def _require_company_management(self, session: Session, company_id: UUID) -> None:
        if not self._has_company_access(session, company_id):
            raise ValueError(
                "Anda tidak memiliki hak mengelola perusahaan ini."
            )

    def _require_global_admin(self) -> None:
        if not self.is_global_admin:
            raise ValueError(
                "Hanya administrator pusat yang dapat mengelola perusahaan."
            )

    @staticmethod
    def _to_snapshot(company: Company, can_manage: bool) -> CompanySnapshot:
        return CompanySnapshot(
            id=company.id,
            code=company.code,
            name=company.name,
            tax_id=company.tax_id or "",
            address=company.address or "",
            phone=company.phone or "",
            email=company.email or "",
            currency_code=company.currency_code,
            is_active=company.is_active,
            can_manage=can_manage,
        )

    def _mutate(
        self, operation: Callable[[Session], None], success_message: str
    ) -> None:
        self.state.error_message = ""
        self.state.success_message = ""
        try:
            # Group mode (konsolidasi) bersifat read-only untuk semua penulisan.
            self.require_writable()
            with get_db_session() as session:
                operation(session)
        except ValueError as exc:
            self.state.error_message = str(exc)
            logger.warning("Company operation rejected: %s", exc)
        except IntegrityError as exc:
            self.state.error_message = (
                "Perusahaan masih digunakan atau melanggar aturan integritas."
            )
            logger.warning("Company operation integrity error: %s", exc)
        except Exception:
            logger.exception("Unexpected error during company operation")
            self.state.error_message = "Terjadi kesalahan tak terduga."
        else:
            self.state.success_message = success_message
        self.refresh()

    def _notify(self) -> None:
        if self.on_change:
            self.on_change()
