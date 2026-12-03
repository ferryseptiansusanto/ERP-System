from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Callable, List, Optional, Sequence, Set
from uuid import UUID

from sqlalchemy import or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from core.base_logic import BaseLogic
from core.database import get_db_session
from core.security import hash_password
from model.models import (
    Branch,
    Company,
    Permission,
    PermissionEffect,
    Role,
    User,
    UserAssignment,
    UserAssignmentBranch,
    UserAssignmentRole,
    UserBranchAccess,
    UserCompanyAccess,
    UserPermissionOverride,
)
from modules.identity.identity_service import seed_default_roles, seed_permissions
from modules.login.login_state import UserSnapshot
from modules.user_manager.user_manager_state import (
    AssignmentData,
    AssignmentInput,
    BranchItem,
    CompanyItem,
    PermissionItem,
    PermissionOverrideData,
    PermissionOverrideInput,
    RoleItem,
    UserEditorData,
    UserItem,
    UserState,
)

if TYPE_CHECKING:
    from core.permissions import EffectivePermissions

logger = logging.getLogger(__name__)


class UserLogic(BaseLogic):
    """Business logic and data access for the User Management module."""

    module_id = "user_manager"

    def __init__(
        self,
        state: UserState,
        on_change: Callable[[], None],
        current_user: Optional[UserSnapshot] = None,
        permissions: Optional["EffectivePermissions"] = None,
    ) -> None:
        super().__init__(state, on_change, permissions=permissions)
        self.current_user = current_user

    # ------------------------------------------------------------------
    # Acting-user scope (hierarchy level + assigned companies/branches)
    # ------------------------------------------------------------------
    @property
    def acting_level(self) -> int:
        """Return the acting user's hierarchy level (0 means unrestricted).

        Uses only already-loaded attributes: ``current_user`` may be detached
        from its session, where touching ``user.role`` would raise
        ``DetachedInstanceError``.
        """
        user = self.current_user
        if user is None:
            return 0
        if getattr(user, "is_superadmin", False) or getattr(
            user, "is_superuser", False
        ):
            return 0
        level = getattr(user, "role_hierarchy_level", None)
        if level is not None:
            return int(level)
        role = user.__dict__.get("role")
        if role is None:
            return 99
        return int(role.hierarchy_level)

    def _acting_level(self, session: Session) -> int:
        """Authoritative hierarchy level of the acting user, from the database."""
        user = self.current_user
        if user is None:
            return 0
        if getattr(user, "is_superadmin", False) or getattr(
            user, "is_superuser", False
        ):
            return 0
        user_id = getattr(user, "id", None)
        if user_id is not None:
            row = (
                session.query(Role.hierarchy_level)
                .join(User, User.role_id == Role.id)
                .filter(User.id == user_id)
                .first()
            )
            if row is not None:
                return int(row[0])
        return self.acting_level

    def _require_assignable_roles(
        self, session: Session, role_ids: List[UUID]
    ) -> None:
        """Refuse roles at or above the acting user's hierarchy level.

        The editor UI already hides those roles, but the logic must enforce it
        too: otherwise a crafted request could grant an admin-level role.
        """
        level = self._acting_level(session)
        if level == 0 or not role_ids:
            return
        rows = (
            session.query(Role.id, Role.hierarchy_level)
            .filter(Role.id.in_(role_ids))
            .all()
        )
        found = {row[0] for row in rows}
        missing = set(role_ids) - found
        if missing:
            raise ValueError("Role pada penugasan tidak ditemukan.")
        for role_level in (row[1] for row in rows):
            if role_level <= level:
                raise ValueError(
                    "Anda tidak dapat memberikan role setara atau lebih tinggi "
                    "dari level Anda."
                )

    def _scoped_company_ids(self, session: Session) -> Optional[Set[UUID]]:
        """Return the companies the acting admin may manage (None = all)."""
        level = self.acting_level
        if level <= 1:
            return None
        user = self.current_user
        if user is None:
            return None
        company_ids = {
            company_id
            for (company_id,) in session.query(UserAssignment.company_id).filter(
                UserAssignment.user_id == user.id
            )
        }
        company_ids.update(
            company_id
            for (company_id,) in session.query(UserCompanyAccess.company_id).filter(
                UserCompanyAccess.user_id == user.id
            )
        )
        branch_company_ids = (
            session.query(Branch.company_id)
            .join(UserAssignmentBranch, UserAssignmentBranch.branch_id == Branch.id)
            .join(
                UserAssignment,
                UserAssignment.id == UserAssignmentBranch.assignment_id,
            )
            .filter(UserAssignment.user_id == user.id)
        )
        company_ids.update(company_id for (company_id,) in branch_company_ids)
        legacy_branch_company_ids = (
            session.query(Branch.company_id)
            .join(UserBranchAccess, UserBranchAccess.branch_id == Branch.id)
            .filter(UserBranchAccess.user_id == user.id)
        )
        company_ids.update(company_id for (company_id,) in legacy_branch_company_ids)
        return company_ids

    def _assignable_roles_query(self, session: Session):
        """Return the roles the acting admin may hand out."""
        query = session.query(Role)
        level = self.acting_level
        if level == 0:
            return query
        return query.filter(Role.hierarchy_level > level)

    def _visible_branch_ids(
        self, session: Session, company_id: UUID
    ) -> Optional[Set[UUID]]:
        """Return branches the acting admin may assign (None = all)."""
        level = self.acting_level
        if level <= 1:
            return None
        user = self.current_user
        if user is None:
            return None
        branch_ids = {
            branch_id
            for (branch_id,) in session.query(UserAssignmentBranch.branch_id)
            .join(
                UserAssignment,
                UserAssignment.id == UserAssignmentBranch.assignment_id,
            )
            .filter(
                UserAssignment.user_id == user.id,
                UserAssignmentBranch.company_id == company_id,
                UserAssignment.is_all_branches.is_(False),
            )
        }
        if session.query(UserAssignment.id).filter(
            UserAssignment.user_id == user.id,
            UserAssignment.company_id == company_id,
            UserAssignment.is_all_branches.is_(True),
        ).first():
            return None
        if session.query(UserCompanyAccess.id).filter(
            UserCompanyAccess.user_id == user.id,
            UserCompanyAccess.company_id == company_id,
        ).first():
            return None
        branch_ids.update(
            branch_id
            for (branch_id,) in session.query(UserBranchAccess.branch_id)
            .join(Branch, UserBranchAccess.branch_id == Branch.id)
            .filter(
                UserBranchAccess.user_id == user.id,
                Branch.company_id == company_id,
            )
        )
        return branch_ids

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------
    def refresh(self) -> None:
        """Load roles and users from the database, then notify the view."""
        self.state.is_loading = True
        self._notify()
        try:
            with get_db_session() as session:
                # Bootstrap idempotent sebelum SELECT; lihat catatan di
                # RoleLogic.refresh() — sengaja tidak lewat _mutate().
                seed_default_roles(session)
                seed_permissions(session)
                self.state.roles = self._load_roles(session)
                self.state.users = self._load_users(session)
        except Exception:
            logger.exception("Failed to load user management data")
            self.state.error_message = "Gagal memuat data user dari database."
        finally:
            self.state.is_loading = False
        self._notify()

    def set_search(self, query: str) -> None:
        """Update the search filter and reload the user list."""
        self.state.search_query = (query or "").strip()
        self.refresh()

    def load_editor_data(self, user_id: Optional[UUID] = None) -> UserEditorData:
        """Load assignment catalogs and any existing data for the editor."""
        with get_db_session() as session:
            # Katalog izin harus lengkap sebelum editor assignment dibangun.
            # Seeding idempotent ini berbagi sesi dengan pembacaan di bawah dan
            # sengaja tidak lewat _mutate() (lihat RoleLogic.refresh()).
            seed_permissions(session)
            assignments: List[AssignmentData] = []
            overrides: List[PermissionOverrideData] = []
            if user_id is not None:
                user = self._get_user(session, user_id)
                if user.is_superadmin or user.is_superuser:
                    raise ValueError("Superadmin dan superuser tidak dapat diubah.")
                if self.acting_level > 0:
                    target_level = (
                        user.role.hierarchy_level
                        if user.role is not None
                        else 99
                    )
                    if target_level <= self.acting_level:
                        raise ValueError(
                            "Anda tidak memiliki hak mengubah user pada level ini."
                        )
                assignments = [
                    AssignmentData(
                        company_id=assignment.company_id,
                        is_all_branches=assignment.is_all_branches,
                        branch_ids=[
                            entry.branch_id for entry in assignment.branches
                        ],
                        role_ids=[entry.role_id for entry in assignment.roles],
                        is_default=assignment.is_default,
                        default_branch_id=assignment.default_branch_id,
                    )
                    for assignment in user.assignments
                ]
                overrides = [
                    PermissionOverrideData(
                        permission_id=override.permission_id,
                        effect=override.effect.value,
                    )
                    for override in user.permission_overrides
                ]

            company_ids = self._scoped_company_ids(session)
            companies = session.query(Company).order_by(Company.name).all()
            if company_ids is not None:
                companies = [
                    company for company in companies if company.id in company_ids
                ]
            allowed_company_ids = {company.id for company in companies}

            branches: List[BranchItem] = []
            for branch in (
                session.query(Branch)
                .order_by(Branch.company_id, Branch.name)
                .all()
            ):
                if branch.company_id not in allowed_company_ids:
                    continue
                visible_branch_ids = self._visible_branch_ids(
                    session, branch.company_id
                )
                if (
                    visible_branch_ids is not None
                    and branch.id not in visible_branch_ids
                ):
                    continue
                branches.append(
                    BranchItem(
                        id=branch.id,
                        company_id=branch.company_id,
                        name=branch.name,
                    )
                )

            return UserEditorData(
                companies=[
                    CompanyItem(id=company.id, name=company.name)
                    for company in companies
                ],
                branches=branches,
                permissions=[
                    PermissionItem(
                        id=permission.id,
                        code=permission.code,
                        module_name=permission.module_name,
                        description=permission.description,
                    )
                    for permission in session.query(Permission)
                    .order_by(Permission.module_name, Permission.code)
                    .all()
                ],
                assignments=assignments,
                permission_overrides=overrides,
            )

    def open_editor(
        self, user_id: Optional[UUID] = None
    ) -> Optional[UserEditorData]:
        """Return the editor payload for the view.

        Views render from the state and never catch exceptions or write to it
        (``10-architecture.md``), so failures are mapped to
        ``state.error_message`` here. ``None`` means "nothing to open".
        """
        self.state.error_message = ""
        try:
            return self.load_editor_data(user_id)
        except ValueError as exc:
            self.state.error_message = str(exc)
        except Exception:
            logger.exception("Failed to load user editor data")
            self.state.error_message = "Gagal memuat data penugasan."
        self._notify()
        return None

    def create_user(
        self,
        username: str,
        email: str,
        full_name: str,
        password: str,
        role_id: Optional[UUID],
        is_active: bool,
        assignments: Sequence[AssignmentInput],
        permission_overrides: Sequence[PermissionOverrideInput],
    ) -> None:
        username = username.strip()
        email = email.strip()
        full_name = full_name.strip()

        if not username or not email or not full_name or not password:
            raise ValueError(
                "Username, email, nama lengkap, dan password wajib diisi."
            )

        def mutate(session: Session) -> None:
            self._require("create")
            if session.query(User).filter(User.username == username).first():
                raise ValueError(f"Username '{username}' sudah digunakan.")
            if session.query(User).filter(User.email == email).first():
                raise ValueError(f"Email '{email}' sudah terdaftar.")
            user = User(
                username=username,
                email=email,
                full_name=full_name,
                hashed_password=hash_password(password),
                role_id=role_id,
                is_active=is_active,
            )
            session.add(user)
            session.flush()
            self._replace_user_access(
                session, user, assignments, permission_overrides
            )

        self._mutate(mutate, f"User '{username}' berhasil ditambahkan.")

    def update_user(
        self,
        user_id: UUID,
        full_name: str,
        email: str,
        role_id: Optional[UUID],
        is_active: bool,
        assignments: Sequence[AssignmentInput],
        permission_overrides: Sequence[PermissionOverrideInput],
    ) -> None:
        full_name = full_name.strip()
        email = email.strip()

        if not full_name or not email:
            raise ValueError("Nama lengkap dan email wajib diisi.")

        def mutate(session: Session) -> None:
            self._require("update")
            user = self._get_user(session, user_id)
            if (
                session.query(User)
                .filter(User.email == email, User.id != user_id)
                .first()
            ):
                raise ValueError(f"Email '{email}' sudah digunakan oleh user lain.")
            user.full_name = full_name
            user.email = email
            user.role_id = role_id
            user.is_active = is_active
            user.assignments.clear()
            user.permission_overrides.clear()
            session.flush()
            self._replace_user_access(
                session, user, assignments, permission_overrides
            )

        self._mutate(mutate, "Data user berhasil diperbarui.")

    def delete_user(self, user_id: UUID) -> None:
        def mutate(session: Session) -> None:
            self._require("delete")
            user = self._get_user(session, user_id)
            session.delete(user)

        self._mutate(mutate, "User berhasil dihapus.")

    def change_password(self, user_id: UUID, new_password: str) -> None:
        if not new_password:
            raise ValueError("Password baru wajib diisi.")

        def mutate(session: Session) -> None:
            user = self._get_user(session, user_id)
            user.hashed_password = hash_password(new_password)

        self._mutate(mutate, "Password berhasil diganti.")

    def assign_role(self, user_id: UUID, role_id: Optional[UUID]) -> None:
        def mutate(session: Session) -> None:
            user = self._get_user(session, user_id)
            user.role_id = role_id

        self._mutate(mutate, "Role user berhasil diperbarui.")

    # ------------------------------------------------------------------
    # Data access helpers
    # ------------------------------------------------------------------
    def _load_users(self, session: Session) -> List[UserItem]:
        query = (
            session.query(User)
            .options(joinedload(User.role))
            .outerjoin(Role, User.role_id == Role.id)
            .filter(User.is_superadmin.is_(False), User.is_superuser.is_(False))
        )
        level = self.acting_level
        if level > 0:
            query = query.filter(
                or_(User.role_id.is_(None), Role.hierarchy_level > level)
            )
        search = self.state.search_query.strip()
        if search:
            like = f"%{search}%"
            query = query.filter(
                or_(
                    User.username.ilike(like),
                    User.email.ilike(like),
                    User.full_name.ilike(like),
                )
            )
        users = query.order_by(User.username).all()
        return [self._to_item(user) for user in users]

    def _load_roles(self, session: Session) -> List[RoleItem]:
        roles = self._assignable_roles_query(session).order_by(Role.name).all()
        return [
            RoleItem(
                id=role.id,
                name=role.name,
                code=role.code,
                hierarchy_level=role.hierarchy_level,
                scope_type=role.scope_type,
            )
            for role in roles
        ]

    def _replace_user_access(
        self,
        session: Session,
        user: User,
        assignments: Sequence[AssignmentInput],
        permission_overrides: Sequence[PermissionOverrideInput],
    ) -> None:
        """Validate and stage all assignment and override rows atomically."""
        if not assignments:
            raise ValueError("Tambahkan minimal satu penugasan perusahaan.")
        if sum(1 for assignment in assignments if assignment.is_default) != 1:
            raise ValueError("Pilih tepat satu penugasan perusahaan default.")

        company_ids = [assignment.company_id for assignment in assignments]
        if len(set(company_ids)) != len(company_ids):
            raise ValueError("Perusahaan yang sama tidak boleh ditambahkan dua kali.")

        # ``company_id``/``branch_ids`` come from the assignment form, so they
        # are validated against the acting admin's own scope instead of being
        # trusted as-is.
        allowed_company_ids = self._scoped_company_ids(session)

        for assignment_data in assignments:
            company = session.get(Company, assignment_data.company_id)
            if company is None:
                raise ValueError("Perusahaan pada penugasan tidak ditemukan.")
            if (
                allowed_company_ids is not None
                and company.id not in allowed_company_ids
            ):
                raise ValueError(
                    "Anda tidak berwenang menugaskan perusahaan "
                    f"'{company.name}'."
                )
            if not assignment_data.role_ids:
                raise ValueError(
                    f"Pilih minimal satu role untuk perusahaan '{company.name}'."
                )
            if len(set(assignment_data.role_ids)) != len(assignment_data.role_ids):
                raise ValueError("Role duplikat pada satu penugasan.")
            # A lower-level admin must not grant a role at or above their own.
            self._require_assignable_roles(session, list(assignment_data.role_ids))

            branch_ids = list(assignment_data.branch_ids)
            if assignment_data.is_all_branches:
                if branch_ids:
                    raise ValueError(
                        "Hapus pilihan cabang spesifik saat semua cabang dipilih."
                    )
            elif not branch_ids:
                raise ValueError(
                    f"Pilih minimal satu cabang untuk perusahaan '{company.name}'."
                )
            if len(set(branch_ids)) != len(branch_ids):
                raise ValueError("Cabang duplikat pada satu penugasan.")

            company_branches = {
                branch_id
                for (branch_id,) in session.query(Branch.id)
                .filter(Branch.company_id == company.id)
                .all()
            }
            if not set(branch_ids).issubset(company_branches):
                raise ValueError(
                    f"Cabang yang dipilih bukan milik perusahaan '{company.name}'."
                )
            allowed_branch_ids = self._visible_branch_ids(session, company.id)
            if allowed_branch_ids is not None and not set(branch_ids).issubset(
                allowed_branch_ids
            ):
                raise ValueError(
                    "Anda tidak berwenang menugaskan cabang pada perusahaan "
                    f"'{company.name}'."
                )
            default_branch_id = assignment_data.default_branch_id
            if assignment_data.is_default:
                if default_branch_id is None:
                    raise ValueError("Pilih cabang default untuk penugasan default.")
                if default_branch_id not in company_branches:
                    raise ValueError("Cabang default bukan milik perusahaan terpilih.")
                if not assignment_data.is_all_branches and (
                    default_branch_id not in branch_ids
                ):
                    raise ValueError(
                        "Cabang default harus termasuk cabang yang ditugaskan."
                    )
            elif default_branch_id is not None:
                raise ValueError(
                    "Cabang default hanya dapat dipilih pada penugasan default."
                )

            if any(
                session.get(Role, role_id) is None
                for role_id in assignment_data.role_ids
            ):
                raise ValueError("Role pada penugasan tidak ditemukan.")

            assignment = UserAssignment(
                user_id=user.id,
                company_id=company.id,
                is_all_branches=assignment_data.is_all_branches,
                is_default=assignment_data.is_default,
                default_branch_id=default_branch_id,
            )
            session.add(assignment)
            assignment.branches.extend(
                UserAssignmentBranch(
                    company_id=company.id,
                    branch_id=branch_id,
                )
                for branch_id in branch_ids
            )
            assignment.roles.extend(
                UserAssignmentRole(role_id=role_id)
                for role_id in assignment_data.role_ids
            )

        permission_ids = [
            override.permission_id for override in permission_overrides
        ]
        if len(set(permission_ids)) != len(permission_ids):
            raise ValueError("Permission override duplikat.")
        for override in permission_overrides:
            if session.get(Permission, override.permission_id) is None:
                raise ValueError("Permission override tidak ditemukan.")
            try:
                effect = PermissionEffect(override.effect)
            except ValueError as exc:
                raise ValueError("Efek permission harus ALLOW atau DENY.") from exc
            user.permission_overrides.append(
                UserPermissionOverride(
                    permission_id=override.permission_id,
                    effect=effect,
                )
            )

    def _get_user(self, session: Session, user_id: UUID) -> User:
        user = session.get(User, user_id)
        if user is None:
            raise ValueError("User tidak ditemukan.")
        return user

    @staticmethod
    def _to_item(user: User) -> UserItem:
        return UserItem(
            id=user.id,
            username=user.username,
            email=user.email,
            full_name=user.full_name,
            role_id=user.role_id,
            role_name=user.role.name if user.role else "-",
            is_active=user.is_active,
        )

    # ------------------------------------------------------------------
    # Mutation wrapper (transaction + messaging)
    # ------------------------------------------------------------------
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
            logger.warning("User operation rejected: %s", exc)
        except IntegrityError as exc:
            self.state.error_message = "Data duplikat atau melanggar aturan integritas."
            logger.warning("User operation integrity error: %s", exc)
        except Exception:
            logger.exception("Unexpected error during user operation")
            self.state.error_message = "Terjadi kesalahan tak terduga."
        else:
            self.state.success_message = success_message
        self.refresh()

    def _notify(self) -> None:
        if self.on_change:
            self.on_change()
