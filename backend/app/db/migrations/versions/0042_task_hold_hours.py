"""Tasks taken back after a time with one moderator (D-168)

- projects.task_hold_hours (empty = never): a task given to a moderator and not recorded after
  this many hours is taken back, to be given to someone else. Projects that exist stay empty, so
  nothing changes for them until someone sets the hours on the Rules tab; a new project gets 48
  from the application.

Going back drops the column.

Revision ID: 0042
Revises: 0041
Create Date: 2026-12-02 12:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0042"
down_revision: str | None = "0041"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("projects", sa.Column("task_hold_hours", sa.Integer(), nullable=True))
    op.create_check_constraint(
        op.f("ck_projects_task_hold_hours_range"),
        "projects",
        "task_hold_hours IS NULL OR task_hold_hours BETWEEN 1 AND 720",
    )


def downgrade() -> None:
    op.drop_constraint(op.f("ck_projects_task_hold_hours_range"), "projects", type_="check")
    op.drop_column("projects", "task_hold_hours")
