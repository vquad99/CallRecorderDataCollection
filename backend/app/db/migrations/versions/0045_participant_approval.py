"""An admin approves the people a moderator adds, where the project asks it (D-177)

- participant_project_links.approved_at / approved_by: when the person was approved in this
  project, and by whom. Every link made before is approved (now); a new link is approved at once
  unless a moderator adds the person to a project that asks for approval.
- projects.moderator_participants_need_approval: off for every project; its admins turn it on
  on the Rules tab.

Going back drops the three columns: everyone waiting counts as approved again.

Revision ID: 0045
Revises: 0044
Create Date: 2026-12-04 12:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0045"
down_revision: str | None = "0044"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "participant_project_links",
        sa.Column(
            "approved_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=True,
        ),
    )
    op.add_column(
        "participant_project_links",
        sa.Column("approved_by", sa.Uuid(), nullable=True),
    )
    op.create_foreign_key(
        op.f("fk_participant_project_links_approved_by_users"),
        "participant_project_links",
        "users",
        ["approved_by"],
        ["id"],
        ondelete="RESTRICT",
    )
    op.add_column(
        "projects",
        sa.Column(
            "moderator_participants_need_approval",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
    )


def downgrade() -> None:
    op.drop_column("projects", "moderator_participants_need_approval")
    op.drop_constraint(
        op.f("fk_participant_project_links_approved_by_users"),
        "participant_project_links",
        type_="foreignkey",
    )
    op.drop_column("participant_project_links", "approved_by")
    op.drop_column("participant_project_links", "approved_at")
