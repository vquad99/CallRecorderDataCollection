"""Speaker 1 has the lower speaker ID; QC takes at least the recording's length (D-206)

- projects.speakers_in_id_order: a new task needs participant A (Speaker 1) to have the lower
  speaker ID. Every project, existing ones too, gets it on (the client's rule); tasks made before
  stay as they are.
- projects.qc_takes_recording_length: a QC decision is taken only once the person deciding has had
  the recording open for at least its length. Every project gets it on.
- audio_qc_starts: when each person deciding a task's QC first opened each recording of it, one row
  per recording and person. A task sent back for its consent form and returned with the same
  recording keeps its row; a new recording, or another QC Executive, starts again.

Revision ID: 0052
Revises: 0051
Create Date: 2026-12-15 12:00:00
"""

from collections.abc import Sequence
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision: str = "0052"
down_revision: str | None = "0051"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

STARTS = "audio_qc_starts"


def _stamp(name: str) -> sa.Column[datetime]:
    return sa.Column(
        name, sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
    )


def upgrade() -> None:
    for column in ("speakers_in_id_order", "qc_takes_recording_length"):
        op.add_column(
            "projects",
            sa.Column(column, sa.Boolean(), server_default=sa.text("true"), nullable=False),
        )
    op.create_table(
        STARTS,
        sa.Column("task_id", sa.Uuid(), nullable=False),
        sa.Column("recording_id", sa.Uuid(), nullable=False),
        sa.Column("reviewer_id", sa.Uuid(), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        _stamp("created_at"),
        _stamp("updated_at"),
        sa.ForeignKeyConstraint(
            ["task_id"], ["tasks.id"], name=op.f(f"fk_{STARTS}_task_id_tasks"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["recording_id"],
            ["recordings.id"],
            name=op.f(f"fk_{STARTS}_recording_id_recordings"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["reviewer_id"],
            ["users.id"],
            name=op.f(f"fk_{STARTS}_reviewer_id_users"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{STARTS}")),
        sa.UniqueConstraint("recording_id", "reviewer_id", name=op.f(f"uq_{STARTS}_recording_id")),
    )
    op.create_index(op.f(f"ix_{STARTS}_task_id"), STARTS, ["task_id"])


def downgrade() -> None:
    op.drop_index(op.f(f"ix_{STARTS}_task_id"), table_name=STARTS)
    op.drop_table(STARTS)
    op.drop_column("projects", "qc_takes_recording_length")
    op.drop_column("projects", "speakers_in_id_order")
