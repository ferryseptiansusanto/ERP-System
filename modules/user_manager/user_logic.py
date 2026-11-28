from __future__ import annotations

import logging
from typing import Callable, List, Optional

from sqlalchemy import or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from core.base_logic import BaseLogic
from core.database import get_db_session
from core.security import hash_password
from core.seed import seed_default_roles
from model.models import Role, User
from modules.user_manager.user_state import RoleItem, UserItem, UserState

logger = logging.getLogger(__name__)


class UserLogic(BaseLogic):
    """Business logic and data access for the User Management module."""

    def __init__(self, state: UserState, on_change: Callable[[], None]) -> None:
        super().__init__(state, on_change)

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------
    def refresh(self) -> None:
        """Load roles and users from the database, then notify the view."""
        self.state.is_loading = True
        self._notify()
        try:
            with get_db_session() as session:
                seed_default_roles(session)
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

    def create_user(
        self,
        username: str,
        email: str,
        full_name: str,
        password: str,
        role_id: Optional[int],
        is_active: bool,
    ) -> None:
        username = username.strip()
        email = email.strip()
        full_name = full_name.strip()

        if not username or not email or not full_name or not password:
            raise ValueError(
                "Username, email, nama lengkap, dan password wajib diisi."
            )

        def mutate(session: Session) -> None:
            if session.query(User).filter(User.username == username).first():
                raise ValueError(f"Username '{username}' sudah digunakan.")
            if session.query(User).filter(User.email == email).first():
                raise ValueError(f"Email '{email}' sudah terdaftar.")
            session.add(
                User(
                    username=username,
                    email=email,
                    full_name=full_name,
                    hashed_password=hash_password(password),
                    role_id=role_id,
                    is_active=is_active,
                )
            )

        self._mutate(mutate, f"User '{username}' berhasil ditambahkan.")

    def update_user(
        self,
        user_id: int,
        full_name: str,
        email: str,
        role_id: Optional[int],
        is_active: bool,
    ) -> None:
        full_name = full_name.strip()
        email = email.strip()

        if not full_name or not email:
            raise ValueError("Nama lengkap dan email wajib diisi.")

        def mutate(session: Session) -> None:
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

        self._mutate(mutate, "Data user berhasil diperbarui.")

    def delete_user(self, user_id: int) -> None:
        def mutate(session: Session) -> None:
            user = self._get_user(session, user_id)
            session.delete(user)

        self._mutate(mutate, "User berhasil dihapus.")

    def change_password(self, user_id: int, new_password: str) -> None:
        if not new_password:
            raise ValueError("Password baru wajib diisi.")

        def mutate(session: Session) -> None:
            user = self._get_user(session, user_id)
            user.hashed_password = hash_password(new_password)

        self._mutate(mutate, "Password berhasil diganti.")

    def assign_role(self, user_id: int, role_id: Optional[int]) -> None:
        def mutate(session: Session) -> None:
            user = self._get_user(session, user_id)
            user.role_id = role_id

        self._mutate(mutate, "Role user berhasil diperbarui.")

    # ------------------------------------------------------------------
    # Data access helpers
    # ------------------------------------------------------------------
    def _load_users(self, session: Session) -> List[UserItem]:
        query = session.query(User).options(joinedload(User.role))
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
        roles = session.query(Role).order_by(Role.name).all()
        return [RoleItem(id=role.id, name=role.name, code=role.code) for role in roles]

    def _get_user(self, session: Session, user_id: int) -> User:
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
