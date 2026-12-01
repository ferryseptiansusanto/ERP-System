"""User context preference domain: last active entity/branch/group per user.

The active context of a session lives in ``core/context.py``; this table only
remembers *which* location a user picked last, so the desktop application can
restore it on the next login instead of always falling back to the first
branch. One row per user, updated on every context switch.
"""

from __future__ import annotations

from datetime import datetime
from typing import Optional
from uuid import UUID, uuid4

from sqlalchemy import Boolean, DateTime, ForeignKey, UniqueConstraint, Uuid, func
from sqlalchemy.orm import Mapped, mapped_column

from model.base import Base


class UserContextPreference(Base):
    """Last entity/branch/group a user selected, restored on the next login."""

    __tablename__ = "user_context_preferences"
    __table_args__ = (
        UniqueConstraint("user_id", name="uq_user_context_preference_user"),
    )

    id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid4
    )
    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    entity_id: Mapped[Optional[UUID]] = mapped_column(
        ForeignKey("companies.id", ondelete="CASCADE"), nullable=True
    )
    branch_id: Mapped[Optional[UUID]] = mapped_column(
        ForeignKey("branches.id", ondelete="SET NULL"), nullable=True
    )
    # No foreign key yet: ``ReportingGroup`` lands with the group domain
    # (``model/group.py``, Tahap 4). The column is kept so a saved group
    # preference survives that migration.
    group_id: Mapped[Optional[UUID]] = mapped_column(
        Uuid(as_uuid=True), nullable=True
    )
    is_consolidated: Mapped[bool] = mapped_column(
        Boolean, default=False, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )


__all__ = ["UserContextPreference"]

