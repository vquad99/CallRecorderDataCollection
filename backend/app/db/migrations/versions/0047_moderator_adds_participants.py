"""A moderator adds participants only where an admin of the project allowed it (D-183)

- project_memberships.may_add_participants: false for every member; a project's admins tick the
  moderators who may add people of their own on the Team tab. People added before stay theirs.

Going back drops the column: every moderator may add people again (D-174).

Revision ID: 0047
Revises: 0046
Create Date: 2026-12-04 15:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0047"
down_revision: str | None = "0046"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "project_memberships",
        sa.Column(
            "may_add_participants", sa.Boolean(), server_default=sa.text("false"), nullable=False
        ),
    )


def downgrade() -> None:
    op.drop_column("project_memberships", "may_add_participants")
