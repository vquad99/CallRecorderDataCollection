"""A moderator makes tasks only where an admin of the project allowed it (D-184)

- project_memberships.may_create_tasks: false for every member; a project's admins tick the
  moderators who may make tasks from their own people on the Team tab.

A moderator's own people are those they added (D-174) and, from now on, those an admin gives
them (participant_project_links.added_by_moderator_id, set by the admin): no column for that.

Going back drops the column: every moderator may make tasks from their own people again.

Revision ID: 0048
Revises: 0047
Create Date: 2026-12-05 10:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0048"
down_revision: str | None = "0047"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "project_memberships",
        sa.Column(
            "may_create_tasks", sa.Boolean(), server_default=sa.text("false"), nullable=False
        ),
    )


def downgrade() -> None:
    op.drop_column("project_memberships", "may_create_tasks")
