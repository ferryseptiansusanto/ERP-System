from __future__ import annotations

import logging
from typing import Callable, List

from sqlalchemy import func, or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from core.base_logic import BaseLogic
from core.database import get_db_session
from core.seed import seed_default_roles
from model.models import Permission, Role, RolePermission
from modules.role_manager.role_state import PermissionItem, RoleItem, RoleState

logger = logging.getLogger(__name__)


class RoleLogic(BaseLogic):
    """Business logic and data access for Role & Permission management."""

    def __init__(self, state: RoleState, on_change: Callable[[], None]) -> None:
        super().__init__(state, on_change)

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------
    def refresh(self) -> None:
        """Load roles and permissions from the database, then notify the view."""
        self.state.is_loading = True
        self._notify()
        try:
            with get_db_session() as session:
                seed_default_roles(session)
                self.state.roles = self._load_roles(session)
                self.state.permissions = self._load_permissions(session)
        except Exception:
            logger.exception("Failed to load role & permission data")
            self.state.error_message = "Gagal memuat data role & permission."
        finally:
            self.state.is_loading = False
        self._notify()

    def set_search(self, query: str) -> None:
        """Update the search filter and reload both lists."""
        self.state.search_query = (query or "").strip()
        self.refresh()

    def create_role(self, code: str, name: str, description: str) -> None:
        code = code.strip()
        name = name.strip()
        description = description.strip()

        if not code or not name:
            raise ValueError("Kode dan nama role wajib diisi.")

        def mutate(session: Session) -> None:
            if session.query(Role).filter(Role.code == code).first():
                raise ValueError(f"Kode role '{code}' sudah digunakan.")
            if session.query(Role).filter(Role.name == name).first():
                raise ValueError(f"Nama role '{name}' sudah digunakan.")
            session.add(Role(code=code, name=name, description=description or None))

        self._mutate(mutate, f"Role '{name}' berhasil ditambahkan.")

    def update_role(
        self, role_id: int, name: str, description: str, is_active: bool
    ) -> None:
        name = name.strip()
        description = description.strip()

        if not name:
            raise ValueError("Nama role wajib diisi.")

        def mutate(session: Session) -> None:
            role = self._get_role(session, role_id)
            if (
                session.query(Role)
                .filter(Role.name == name, Role.id != role_id)
                .first()
            ):
                raise ValueError(f"Nama role '{name}' sudah digunakan.")
            role.name = name
            role.description = description or None
            role.is_active = is_active

        self._mutate(mutate, "Role berhasil diperbarui.")

    def delete_role(self, role_id: int) -> None:
        def mutate(session: Session) -> None:
            role = self._get_role(session, role_id)
            if role.users:
                raise ValueError(
                    "Role masih digunakan oleh satu atau lebih user dan tidak dapat dihapus."
                )
            # Role.permissions uses cascade="all, delete-orphan", so linked
            # role_permissions rows are removed together with the role.
            session.delete(role)

        self._mutate(mutate, "Role berhasil dihapus.")

    def create_permission(
        self, code: str, module_name: str, description: str
    ) -> None:
        code = code.strip()
        module_name = module_name.strip()
        description = description.strip()

        if not code or not module_name:
            raise ValueError("Kode dan nama modul permission wajib diisi.")

        def mutate(session: Session) -> None:
            if session.query(Permission).filter(Permission.code == code).first():
                raise ValueError(f"Kode permission '{code}' sudah digunakan.")
            session.add(
                Permission(
                    code=code,
                    module_name=module_name,
                    description=description or None,
                )
            )

        self._mutate(mutate, f"Permission '{code}' berhasil ditambahkan.")

    def update_permission(
        self, permission_id: int, code: str, module_name: str, description: str
    ) -> None:
        code = code.strip()
        module_name = module_name.strip()
        description = description.strip()

        if not code or not module_name:
            raise ValueError("Kode dan nama modul permission wajib diisi.")

        def mutate(session: Session) -> None:
            permission = self._get_permission(session, permission_id)
            if (
                session.query(Permission)
                .filter(Permission.code == code, Permission.id != permission_id)
                .first()
            ):
                raise ValueError(f"Kode permission '{code}' sudah digunakan.")
            permission.code = code
            permission.module_name = module_name
            permission.description = description or None

        self._mutate(mutate, "Permission berhasil diperbarui.")

    def delete_permission(self, permission_id: int) -> None:
        def mutate(session: Session) -> None:
            permission = self._get_permission(session, permission_id)
            for link in list(permission.roles):
                session.delete(link)
            session.delete(permission)

        self._mutate(mutate, "Permission berhasil dihapus.")

    def get_role_permission_ids(self, role_id: int) -> List[int]:
        """Return the permission ids currently assigned to a role."""
        with get_db_session() as session:
            rows = (
                session.query(RolePermission.permission_id)
                .filter(RolePermission.role_id == role_id)
                .all()
            )
        return [row[0] for row in rows]

    def sync_role_permissions(
        self, role_id: int, permission_ids: List[int]
    ) -> None:
        desired = set(permission_ids)

        def mutate(session: Session) -> None:
            role = self._get_role(session, role_id)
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
            )
            for role, count in rows
        ]

    def _load_permissions(self, session: Session) -> List[PermissionItem]:
        query = session.query(Permission)
        search = self.state.search_query.strip()
        if search:
            like = f"%{search}%"
            query = query.filter(
                or_(
                    Permission.code.ilike(like),
                    Permission.module_name.ilike(like),
                    Permission.description.ilike(like),
                )
            )
        permissions = query.order_by(Permission.module_name, Permission.code).all()
        return [
            PermissionItem(
                id=permission.id,
                code=permission.code,
                module_name=permission.module_name,
                description=permission.description or "",
            )
            for permission in permissions
        ]

    def _get_role(self, session: Session, role_id: int) -> Role:
        role = session.get(Role, role_id)
        if role is None:
            raise ValueError("Role tidak ditemukan.")
        return role

    def _get_permission(self, session: Session, permission_id: int) -> Permission:
        permission = session.get(Permission, permission_id)
        if permission is None:
            raise ValueError("Permission tidak ditemukan.")
        return permission

    # ------------------------------------------------------------------
    # Mutation wrapper (transaction + messaging)
    # ------------------------------------------------------------------
    def _mutate(
        self, operation: Callable[[Session], None], success_message: str
    ) -> None:
        self.state.error_message = ""
        self.state.success_message = ""
        try:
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
