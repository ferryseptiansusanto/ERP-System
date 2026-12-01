# ---- file: modules/accounting/coa/coa_logic.py ----
from __future__ import annotations
from uuid import UUID

import logging
from typing import TYPE_CHECKING
from typing import Callable, List, Optional

from sqlalchemy import or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from core.access_scope import AccessScope
from core.base_logic import BaseLogic
from core.database import get_db_session
from model.models import AccountType, ChartOfAccounts
from modules.accounting.coa.coa_state import AccountSnapshot, CoaState

if TYPE_CHECKING:
    from core.permissions import EffectivePermissions

logger = logging.getLogger(__name__)


class CoaLogic(BaseLogic):
    """Business logic and data access for the Chart of Accounts module."""

    module_id = "accounting_coa"

    def __init__(
        self,
        state: CoaState,
        on_change: Callable[[], None],
        scope: Optional[AccessScope] = None,
        permissions: Optional["EffectivePermissions"] = None,
    ) -> None:
        super().__init__(
            state, on_change, permissions=permissions, scope=scope
        )

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------
    def refresh(self) -> None:
        """Load accounts from the database."""
        self.state.is_loading = True
        self._notify()
        try:
            with get_db_session() as session:
                self.state.accounts = self._load_accounts(session)
        except Exception:
            logger.exception("Failed to load chart of accounts data")
            self.state.error_message = "Gagal memuat data chart of accounts."
        finally:
            self.state.is_loading = False
        self._notify()

    def set_search(self, query: str) -> None:
        """Update the search filter and reload the list."""
        self.state.search_query = (query or "").strip()
        self.refresh()

    def create_account(
        self,
        code: str,
        name: str,
        account_type: str,
        parent_id: Optional[UUID],
        is_active: bool,
    ) -> None:
        code = code.strip()
        name = name.strip()

        def mutate(session: Session) -> None:
            self._require("create")
            self.scope.require_company("menambah akun")
            if not code or not name:
                raise ValueError("Kode dan nama akun wajib diisi.")
            try:
                parsed_type = AccountType(account_type)
            except ValueError:
                raise ValueError("Tipe akun tidak valid.")
            if session.query(ChartOfAccounts).filter(
                ChartOfAccounts.code == code
            ).first():
                raise ValueError(f"Kode akun '{code}' sudah digunakan.")
            if parent_id and session.get(ChartOfAccounts, parent_id) is None:
                raise ValueError("Akun induk tidak ditemukan.")
            session.add(
                ChartOfAccounts(
                    **self.scope.stamp_company(),
                    code=code,
                    name=name,
                    account_type=parsed_type,
                    parent_id=parent_id,
                    is_active=is_active,
                )
            )

        self._mutate(mutate, f"Akun '{name}' berhasil ditambahkan.")

    def update_account(
        self,
        account_id: Optional[UUID],
        name: str,
        account_type: str,
        parent_id: Optional[UUID],
        is_active: bool,
    ) -> None:
        name = name.strip()

        def mutate(session: Session) -> None:
            if not name:
                raise ValueError("Nama akun wajib diisi.")
            try:
                parsed_type = AccountType(account_type)
            except ValueError:
                raise ValueError("Tipe akun tidak valid.")
            account = self._get_account(session, account_id)
            if parent_id and parent_id == account_id:
                raise ValueError("Akun tidak dapat menjadi induknya sendiri.")
            if parent_id and session.get(ChartOfAccounts, parent_id) is None:
                raise ValueError("Akun induk tidak ditemukan.")
            account.name = name
            account.account_type = parsed_type
            account.parent_id = parent_id
            account.is_active = is_active

        self._mutate(mutate, "Akun berhasil diperbarui.")

    def delete_account(self, account_id: UUID) -> None:
        def mutate(session: Session) -> None:
            self._require("delete")
            account = self._get_account(session, account_id)
            if account.children:
                raise ValueError("Akun masih memiliki anak dan tidak dapat dihapus.")
            session.delete(account)

        self._mutate(mutate, "Akun berhasil dihapus.")

    # ------------------------------------------------------------------
    # Data access helpers
    # ------------------------------------------------------------------
    def _load_accounts(self, session: Session) -> List[AccountSnapshot]:
        query = session.query(ChartOfAccounts)
        query = self.scope.apply_with_shared(query, ChartOfAccounts)
        search = self.state.search_query.strip()
        if search:
            like = f"%{search}%"
            query = query.filter(
                or_(
                    ChartOfAccounts.code.ilike(like),
                    ChartOfAccounts.name.ilike(like),
                )
            )
        accounts = query.order_by(ChartOfAccounts.code).all()
        return [self._to_snapshot(account) for account in accounts]

    def _get_account(self, session: Session, account_id: UUID) -> ChartOfAccounts:
        account = session.get(ChartOfAccounts, account_id)
        if account is None:
            raise ValueError("Akun tidak ditemukan.")
        # Company-level master data: a NULL company_id marks a shared template
        # row every company may use (see AccessScope.apply_with_shared).
        if not self.scope.matches_company_or_shared(account.company_id):
            raise ValueError("Akun tidak ditemukan pada perusahaan aktif.")
        return account

    @staticmethod
    def _to_snapshot(account: ChartOfAccounts) -> AccountSnapshot:
        return AccountSnapshot(
            id=account.id,
            code=account.code,
            name=account.name,
            account_type=account.account_type.value,
            parent_code=account.parent.code if account.parent else "-",
            is_active=account.is_active,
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
            # Group mode (consolidation) is read-only: there is no single
            # company/branch to own the write.
            self.require_writable()
            with get_db_session() as session:
                operation(session)
        except ValueError as exc:
            self.state.error_message = str(exc)
            logger.warning("CoA operation rejected: %s", exc)
        except IntegrityError as exc:
            self.state.error_message = (
                "Data duplikat atau melanggar aturan integritas."
            )
            logger.warning("CoA operation integrity error: %s", exc)
        except Exception:
            logger.exception("Unexpected error during CoA operation")
            self.state.error_message = "Terjadi kesalahan tak terduga."
        else:
            self.state.success_message = success_message
        self.refresh()

    def _notify(self) -> None:
        if self.on_change:
            self.on_change()
