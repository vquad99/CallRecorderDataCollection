"""At most N minutes of speaking time per speaker in a project (D-213)

- projects.max_speaking_minutes_per_speaker: a speaker's speaking time is half the length of the
  current recording of each of their tasks that counts (not cancelled or rejected); a new task,
  or a recording or call of a task, is refused for a speaker who already has this many minutes.
  Empty = no limit. Existing projects get no limit, so nothing changes until an admin sets it on
  the Rules tab; a new project gets 30 (the client's rule, 2026-12-18).

Revision ID: 0053
Revises: 0052
Create Date: 2026-12-18 12:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0053"
down_revision: str | None = "0052"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

COLUMN = "max_speaking_minutes_per_speaker"


def upgrade() -> None:
    op.add_column("projects", sa.Column(COLUMN, sa.Integer(), nullable=True))
    op.create_check_constraint(
        op.f("ck_projects_max_speaking_minutes_range"),
        "projects",
        f"{COLUMN} IS NULL OR {COLUMN} >= 1",
    )


def downgrade() -> None:
    op.drop_constraint(op.f("ck_projects_max_speaking_minutes_range"), "projects", type_="check")
    op.drop_column("projects", COLUMN)
