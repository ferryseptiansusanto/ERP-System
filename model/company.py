"""Company domain: the legal entity (``companies``) and its ``branches``."""

from __future__ import annotations

from typing import List, Optional
from uuid import UUID

from sqlalchemy import ForeignKey, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from model.base import AuditMixin, Base


class Company(AuditMixin, Base):
    __tablename__ = "companies"

    code: Mapped[str] = mapped_column(String(20), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    tax_id: Mapped[Optional[str]] = mapped_column(
        String(30), unique=True, nullable=True
    )  # NPWP
    address: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    phone: Mapped[Optional[str]] = mapped_column(String(30), nullable=True)
    email: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    currency_code: Mapped[str] = mapped_column(
        String(10), default="IDR", nullable=False
    )

    warehouses: Mapped[List["Warehouse"]] = relationship(back_populates="company")
    branches: Mapped[List["Branch"]] = relationship(
        back_populates="company", cascade="all, delete-orphan"
    )
    user_accesses: Mapped[List["UserCompanyAccess"]] = relationship(
        back_populates="company", cascade="all, delete-orphan"
    )


class Branch(AuditMixin, Base):
    __tablename__ = "branches"
    __table_args__ = (
        UniqueConstraint("company_id", "code", name="uq_branch_company_code"),
        UniqueConstraint("id", "company_id", name="uq_branch_id_company"),
    )

    company_id: Mapped[UUID] = mapped_column(
        ForeignKey("companies.id", ondelete="RESTRICT"), nullable=False
    )
    code: Mapped[str] = mapped_column(String(20), nullable=False)
    name: Mapped[str] = mapped_column(String(100), nullable=False)

    company: Mapped["Company"] = relationship(back_populates="branches")
    warehouses: Mapped[List["Warehouse"]] = relationship(
        back_populates="branch", viewonly=True
    )
    user_accesses: Mapped[List["UserBranchAccess"]] = relationship(
        back_populates="branch", cascade="all, delete-orphan"
    )


__all__ = ["Branch", "Company"]
