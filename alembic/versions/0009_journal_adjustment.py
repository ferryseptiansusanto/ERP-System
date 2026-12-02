"""Adjustment journals and restatement linkage.

Tahap 6 — ``23-period-closing.md``. A period that is ``CLOSED`` still accepts an
*adjustment* journal, and a ``LOCKED`` period accepts nothing. To enforce that
rule the journal header must record two facts:

* ``is_adjustment`` — the entry is a correction, not an ordinary posting;
* ``source_period`` — the closed/locked ``YYYY-MM`` period a restatement
  corrects. It is only valid on an adjustment journal.

Existing rows are ordinary, non-adjustment journals: ``is_adjustment`` is added
with a ``false`` server default, the backfill is implicit, and the default is
dropped again so the model remains the single source of the Python default.

Revision ID: 0009_journal_adjustment
Revises: 0008_period_closing_snapshot
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "0009_journal_adjustment"
down_revision: Union[str, Sequence[str], None] = "0008_period_closing_snapshot"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "journal_entries",
        sa.Column(
            "is_adjustment",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
    )
    op.add_column(
        "journal_entries",
        sa.Column("source_period", sa.String(length=7), nullable=True),
    )
    # The server default only exists for the backfill.
    op.alter_column(
        "journal_entries", "is_adjustment", server_default=None
    )
    op.create_check_constraint(
        "ck_journal_entry_source_period_adjustment",
        "journal_entries",
        "source_period IS NULL OR is_adjustment",
    )
    op.create_check_constraint(
        "ck_journal_entry_source_period_format",
        "journal_entries",
        "source_period IS NULL OR "
        "source_period ~ '^[0-9]{4}-(0[1-9]|1[0-2])$'",
    )


def downgrade() -> None:
    op.drop_constraint(
        "ck_journal_entry_source_period_format",
        "journal_entries",
        type_="check",
    )
    op.drop_constraint(
        "ck_journal_entry_source_period_adjustment",
        "journal_entries",
        type_="check",
    )
    op.drop_column("journal_entries", "source_period")
    op.drop_column("journal_entries", "is_adjustment")
