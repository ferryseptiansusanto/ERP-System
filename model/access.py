"""Access domain: company/branch access, assignments, permission overrides.

These tables connect a ``User`` to the company/branch scope it may operate in.
They own their timestamps, so they inherit ``Base`` directly.
"""

from __future__ import annotations

from datetime import datetime
from typing import List, Optional
from uuid import UUID, uuid4

from sqlalchemy import (
    Boolean,
    DateTime,
    Enum,
    ForeignKey,
    ForeignKeyConstraint,
    UniqueConstraint,
    Uuid,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from model.base import Base, PermissionEffect


class UserCompanyAccess(Base):
    __tablename__ = "user_company_access"
    __table_args__ = (
        UniqueConstraint("user_id", "company_id", name="uq_user_company_access"),
    )

    id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid4
    )
    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    company_id: Mapped[UUID] = mapped_column(
        ForeignKey("companies.id", ondelete="CASCADE"), nullable=False
    )
    is_default: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    user: Mapped["User"] = relationship(back_populates="company_accesses")
    company: Mapped["Company"] = relationship(back_populates="user_accesses")


class UserBranchAccess(Base):
    __tablename__ = "user_branch_access"
    __table_args__ = (
        UniqueConstraint("user_id", "branch_id", name="uq_user_branch_access"),
    )

    id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid4
    )
    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    branch_id: Mapped[UUID] = mapped_column(
        ForeignKey("branches.id", ondelete="CASCADE"), nullable=False
    )
    is_default: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    user: Mapped["User"] = relationship(back_populates="branch_accesses")
    branch: Mapped["Branch"] = relationship(back_populates="user_accesses")


class UserAssignment(Base):
    __tablename__ = "user_assignments"
    __table_args__ = (
        UniqueConstraint("user_id", "company_id", name="uq_user_assignment_company"),
        UniqueConstraint("id", "company_id", name="uq_user_assignment_id_company"),
        ForeignKeyConstraint(
            ["default_branch_id", "company_id"],
            ["branches.id", "branches.company_id"],
            name="fk_user_assignment_default_branch_company",
        ),
    )

    id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid4
    )
    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    company_id: Mapped[UUID] = mapped_column(
        ForeignKey("companies.id", ondelete="CASCADE"), nullable=False
    )
    default_branch_id: Mapped[Optional[UUID]] = mapped_column(
        Uuid(as_uuid=True), nullable=True
    )
    is_all_branches: Mapped[bool] = mapped_column(
        Boolean, default=False, nullable=False
    )
    is_default: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    user: Mapped["User"] = relationship(back_populates="assignments")
    company: Mapped["Company"] = relationship()
    branches: Mapped[List["UserAssignmentBranch"]] = relationship(
        back_populates="assignment", cascade="all, delete-orphan"
    )
    roles: Mapped[List["UserAssignmentRole"]] = relationship(
        back_populates="assignment", cascade="all, delete-orphan"
    )


class UserAssignmentBranch(Base):
    __tablename__ = "user_assignment_branches"
    __table_args__ = (
        UniqueConstraint(
            "assignment_id", "branch_id", name="uq_user_assignment_branch"
        ),
        ForeignKeyConstraint(
            ["assignment_id", "company_id"],
            ["user_assignments.id", "user_assignments.company_id"],
            name="fk_user_assignment_branch_assignment_company",
        ),
        ForeignKeyConstraint(
            ["branch_id", "company_id"],
            ["branches.id", "branches.company_id"],
            name="fk_user_assignment_branch_branch_company",
        ),
    )

    id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid4
    )
    assignment_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), nullable=False
    )
    company_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    branch_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)

    assignment: Mapped["UserAssignment"] = relationship(back_populates="branches")
    branch: Mapped["Branch"] = relationship(viewonly=True)


class UserAssignmentRole(Base):
    __tablename__ = "user_assignment_roles"
    __table_args__ = (
        UniqueConstraint("assignment_id", "role_id", name="uq_user_assignment_role"),
    )

    id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid4
    )
    assignment_id: Mapped[UUID] = mapped_column(
        ForeignKey("user_assignments.id", ondelete="CASCADE"), nullable=False
    )
    role_id: Mapped[UUID] = mapped_column(
        ForeignKey("roles.id", ondelete="RESTRICT"), nullable=False
    )

    assignment: Mapped["UserAssignment"] = relationship(back_populates="roles")
    role: Mapped["Role"] = relationship(back_populates="assignment_roles")


class UserPermissionOverride(Base):
    __tablename__ = "user_permission_overrides"
    __table_args__ = (
        UniqueConstraint("user_id", "permission_id", name="uq_user_permission"),
    )

    id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid4
    )
    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    permission_id: Mapped[UUID] = mapped_column(
        ForeignKey("permissions.id", ondelete="CASCADE"), nullable=False
    )
    effect: Mapped[PermissionEffect] = mapped_column(
        Enum(PermissionEffect), nullable=False
    )

    user: Mapped["User"] = relationship(back_populates="permission_overrides")
    permission: Mapped["Permission"] = relationship()


__all__ = [
    "UserAssignment",
    "UserAssignmentBranch",
    "UserAssignmentRole",
    "UserBranchAccess",
    "UserCompanyAccess",
    "UserPermissionOverride",
]
