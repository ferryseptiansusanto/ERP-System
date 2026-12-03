from __future__ import annotations
from uuid import UUID

import logging
from typing import TYPE_CHECKING, Callable, Dict, List, Optional

from sqlalchemy import func, or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from core.base_logic import BaseLogic
from core.database import get_db_session
from core.module_catalog import (
    ACTION_BY_KEY,
    build_code,
    installed_modules,
)
from model.models import Permission, Role, RolePermission, User
from modules.identity.identity_service import (
    seed_default_role_permissions,
    seed_default_roles,
    seed_permissions,
)
from modules.login.login_state import UserSnapshot
from modules.role_manager.role_manager_state import (
    ModulePermissionRow,
    PermissionActionItem,
    RoleItem,
    RoleState,
)

if TYPE_CHECKING:
    from core.permissions import EffectivePermissions

logger = logging.getLogger(__name__)


def _role_level(user: UserSnapshot) -> int:
    """Hierarchy level of ``user``'s role without triggering a lazy load.

    ``current_user`` is a ``UserSnapshot``: ``role_hierarchy_level`` and
    ``role`` are plain values copied while the login session was open, so no
    attribute here can raise ``DetachedInstanceError``.
    """
    value = getattr(user, "role_hierarchy_level", None)
    if value is not None:
        return int(value)
    role = user.__dict__.get("role")
    if role is not None:
        return int(role.hierarchy_level)
    return 99


class RoleLogic(BaseLogic):
    """Business logic and data access for Role & Permission management."""

    module_id = "role_manager"

    def __init__(
        self,
        state: RoleState,
        on_change: Callable[[], None],
        current_user: Optional[UserSnapshot] = None,
        permissions: Optional["EffectivePermissions"] = None,
    ) -> None:
        super().__init__(state, on_change, permissions=permissions)
        self.current_user = current_user

    # ------------------------------------------------------------------
    # Acting-user hierarchy
    # ------------------------------------------------------------------
    @property
    def acting_level(self) -> int:
        """Hierarchy level of the acting user (0 = unrestricted).

        Attribute-only: never touches the database. Use
        :meth:`_acting_level` inside a transaction when accuracy matters.
        """
        user = self.current_user
        if user is None:
            return 0
        if getattr(user, "is_superadmin", False) or getattr(
            user, "is_superuser", False
        ):
            return 0
        return _role_level(user)

    def _acting_level(self, session: Session) -> int:
        """Authoritative hierarchy level, read from the database."""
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
            role = session.query(User.role_id).filter(User.id == user_id).first()
            if role is not None and role[0] is None:
                return 99
        return _role_level(user)

    def _require_manageable(
        self, hierarchy_level: int, session: Optional[Session] = None
    ) -> None:
        """Refuse changes to roles at or above the acting user's level."""
        level = (
            self._acting_level(session) if session is not None else self.acting_level
        )
        if level == 0:
            return
        if hierarchy_level <= level:
            raise ValueError(
                "Anda hanya dapat mengelola role di bawah level Anda."
            )

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------
    def refresh(self) -> None:
        """Load roles and the permission catalog, then notify the view."""
        self.state.is_loading = True
        self._notify()
        try:
            with get_db_session() as session:
                # Seeding idempotent (INSERT hanya bila belum ada) yang wajib
                # jalan sebelum SELECT di bawah. Sengaja TIDAK lewat _mutate():
                # wrapper itu membuka sesi sendiri lalu memanggil refresh(),
                # sehingga seeding di sini akan rekursif dan memakai dua sesi.
                seed_default_roles(session)
                seed_permissions(session)
                seed_default_role_permissions(session)
                self.state.acting_level = self._acting_level(session)
                self.state.roles = self._load_roles(session)
                self.state.catalog = self._load_catalog(session)
        except Exception:
            logger.exception("Failed to load role & permission data")
            self.state.error_message = "Gagal memuat data role & permission."
        finally:
            self.state.is_loading = False
        self._notify()

    def set_search(self, query: str) -> None:
        """Update the search filter and reload the data."""
        self.state.search_query = (query or "").strip()
        self.refresh()

    def create_role(
        self,
        code: str,
        name: str,
        description: str,
        hierarchy_level: int,
        scope_type: str,
    ) -> None:
        code = code.strip()
        name = name.strip()
        description = description.strip()
        scope_type = scope_type.strip().upper()

        if not code or not name:
            raise ValueError("Kode dan nama role wajib diisi.")
        self._validate_hierarchy(hierarchy_level, scope_type)

        def mutate(session: Session) -> None:
            self._require("create")
            self._require_manageable(hierarchy_level, session)
            if session.query(Role).filter(Role.code == code).first():
                raise ValueError(f"Kode role '{code}' sudah digunakan.")
            if session.query(Role).filter(Role.name == name).first():
                raise ValueError(f"Nama role '{name}' sudah digunakan.")
            session.add(
                Role(
                    code=code,
                    name=name,
                    description=description or None,
                    hierarchy_level=hierarchy_level,
                    scope_type=scope_type,
                )
            )

        self._mutate(mutate, f"Role '{name}' berhasil ditambahkan.")

    def update_role(
        self,
        role_id: Optional[UUID],
        name: str,
        description: str,
        is_active: bool,
        hierarchy_level: int,
        scope_type: str,
    ) -> None:
        name = name.strip()
        description = description.strip()
        scope_type = scope_type.strip().upper()

        if not name:
            raise ValueError("Nama role wajib diisi.")
        self._validate_hierarchy(hierarchy_level, scope_type)

        def mutate(session: Session) -> None:
            self._require("update")
            role = self._get_role(session, role_id)
            # Guard the *new* level and the *current* one, so a lower role
            # cannot be promoted above the acting user's ceiling.
            self._require_manageable(hierarchy_level, session)
            self._require_manageable(role.hierarchy_level, session)
            if (
                session.query(Role)
                .filter(Role.name == name, Role.id != role_id)
                .first()
            ):
                raise ValueError(f"Nama role '{name}' sudah digunakan.")
            role.name = name
            role.description = description or None
            role.is_active = is_active
            role.hierarchy_level = hierarchy_level
            role.scope_type = scope_type

        self._mutate(mutate, "Role berhasil diperbarui.")

    def delete_role(self, role_id: UUID) -> None:
        def mutate(session: Session) -> None:
            self._require("delete")
            role = self._get_role(session, role_id)
            self._require_manageable(role.hierarchy_level, session)
            if role.users or role.assignment_roles:
                raise ValueError(
                    "Role masih digunakan oleh satu atau lebih user dan tidak "
                    "dapat dihapus."
                )
            # Role.permissions uses cascade="all, delete-orphan", so linked
            # role_permissions rows are removed together with the role.
            session.delete(role)

        self._mutate(mutate, "Role berhasil dihapus.")

    def get_role_permission_ids(self, role_id: UUID) -> List[UUID]:
        """Return the permission ids currently assigned to a role."""
        with get_db_session() as session:
            rows = (
                session.query(RolePermission.permission_id)
                .filter(RolePermission.role_id == role_id)
                .all()
            )
        return [row[0] for row in rows]

    def get_permission_matrix(self, role_id: UUID) -> List[ModulePermissionRow]:
        """Return the catalog annotated with the role's current grants."""
        with get_db_session() as session:
            assigned = {
                permission_id
                for (permission_id,) in session.query(RolePermission.permission_id)
                .filter(RolePermission.role_id == role_id)
                .all()
            }
            return self._build_matrix(session, assigned=assigned)

    def sync_role_permissions(
        self, role_id: UUID, permission_ids: List[UUID]
    ) -> None:
        desired = set(permission_ids)

        def mutate(session: Session) -> None:
            self._require("update")
            role = self._get_role(session, role_id)
            self._require_manageable(role.hierarchy_level, session)
            existing = {link.permission_id for link in role.permissions}

            if desired:
                found = (
                    session.query(Permission)
                    .filter(Permission.id.in_(desired))
                    .count()
                )
                if found != len(desired):
                    raise ValueError("Salah satu permission tidak ditemukan.")

            for permission_id in desired - existing:
                role.permissions.append(
                    RolePermission(role_id=role_id, permission_id=permission_id)
                )
            for link in list(role.permissions):
                if link.permission_id in existing - desired:
                    role.permissions.remove(link)

        self._mutate(mutate, "Permission role berhasil diperbarui.")

    # ------------------------------------------------------------------
    # Data access helpers
    # ------------------------------------------------------------------
    def _load_roles(self, session: Session) -> List[RoleItem]:
        search = self.state.search_query.strip()
        like = f"%{search}%" if search else None

        query = (
            session.query(Role, func.count(RolePermission.id))
            .outerjoin(RolePermission, RolePermission.role_id == Role.id)
        )
        if like:
            query = query.filter(or_(Role.code.ilike(like), Role.name.ilike(like)))
        rows = query.group_by(Role.id).order_by(Role.name).all()

        return [
            RoleItem(
                id=role.id,
                code=role.code,
                name=role.name,
                description=role.description or "",
                is_active=role.is_active,
                permission_count=count,
                hierarchy_level=role.hierarchy_level,
                scope_type=role.scope_type,
            )
            for role, count in rows
        ]

    def _load_catalog(self, session: Session) -> List[ModulePermissionRow]:
        """Build the fixed permission catalog with per-action usage counts."""
        usage = dict(
            session.query(
                RolePermission.permission_id, func.count(RolePermission.id)
            )
            .group_by(RolePermission.permission_id)
            .all()
        )
        return self._build_matrix(session, usage=usage)

    def _build_matrix(
        self,
        session: Session,
        assigned: Optional[set[int]] = None,
        usage: Optional[Dict[int, int]] = None,
    ) -> List[ModulePermissionRow]:
        permissions = {p.code: p for p in session.query(Permission).all()}
        assigned = assigned or set()
        usage = usage or {}

        # A search matches the module metadata or any of its permission codes.
        search = self.state.search_query.strip().lower()

        rows: List[ModulePermissionRow] = []
        for module in installed_modules():
            actions: List[PermissionActionItem] = []
            matched = bool(search) and (
                search in module.title.lower()
                or search in module.module_id.lower()
                or search in module.category_title.lower()
            )
            for action_key in module.actions:
                code = build_code(module.module_id, action_key)
                permission = permissions.get(code)
                if search and search in code.lower():
                    matched = True
                actions.append(
                    PermissionActionItem(
                        key=action_key,
                        label=ACTION_BY_KEY[action_key].label,
                        code=code,
                        permission_id=permission.id if permission else None,
                        assigned=bool(permission and permission.id in assigned),
                        role_count=usage.get(permission.id, 0) if permission else 0,
                    )
                )
            if search and not matched:
                continue
            rows.append(
                ModulePermissionRow(
                    module_id=module.module_id,
                    title=module.title,
                    category_id=module.category_id,
                    category_title=module.category_title,
                    actions=actions,
                )
            )
        return rows

    def _get_role(self, session: Session, role_id: UUID) -> Role:
        role = session.get(Role, role_id)
        if role is None:
            raise ValueError("Role tidak ditemukan.")
        return role

    @staticmethod
    def _validate_hierarchy(hierarchy_level: int, scope_type: str) -> None:
        expected_scope = {
            1: "GLOBAL",
            2: "COMPANY",
            3: "BRANCH",
            4: "BRANCH",
        }
        if expected_scope.get(hierarchy_level) != scope_type:
            raise ValueError(
                "Level hierarki harus sesuai dengan cakupan GLOBAL, COMPANY, "
                "atau BRANCH."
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
            logger.warning("Role/permission operation rejected: %s", exc)
        except IntegrityError as exc:
            self.state.error_message = (
                "Data duplikat atau melanggar aturan integritas."
            )
            logger.warning("Role/permission operation integrity error: %s", exc)
        except Exception:
            logger.exception("Unexpected error during role/permission operation")
            self.state.error_message = "Terjadi kesalahan tak terduga."
        else:
            self.state.success_message = success_message
        self.refresh()

    def _notify(self) -> None:
        if self.on_change:
            self.on_change()