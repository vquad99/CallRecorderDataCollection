"""Moderators add their own participants and make tasks from them (D-174)

- participant_project_links.added_by_moderator_id: the moderator who added this person to this
  project. Empty for everyone added by an admin (every link made before): those people are for
  the project's admins only.
- permissions participants.add_own and tasks.create_own, for the Moderator and the Super Admin
  (who holds every permission but starting calls and recording).

Going back drops the column and the two permissions.

Revision ID: 0043
Revises: 0042
Create Date: 2026-12-03 21:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0043"
down_revision: str | None = "0042"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

PERMISSIONS = ("participants.add_own", "tasks.create_own")
GRANTED_TO = ("SUPER_ADMIN", "MODERATOR")


def upgrade() -> None:
    op.add_column(
        "participant_project_links",
        sa.Column("added_by_moderator_id", sa.Uuid(), nullable=True),
    )
    op.create_foreign_key(
        op.f("fk_participant_project_links_added_by_moderator_id_users"),
        "participant_project_links",
        "users",
        ["added_by_moderator_id"],
        ["id"],
        ondelete="RESTRICT",
    )
    op.create_index(
        op.f("ix_participant_project_links_project_moderator"),
        "participant_project_links",
        ["project_id", "added_by_moderator_id"],
    )
    bind = op.get_bind()
    for code in PERMISSIONS:
        bind.execute(
            sa.text("INSERT INTO permissions (code, description) VALUES (:code, '')"),
            {"code": code},
        )
        bind.execute(
            sa.text(
                "INSERT INTO role_permissions (role_id, permission_id) "
                "SELECT r.id, p.id FROM roles r, permissions p "
                "WHERE r.code = ANY(:roles) AND p.code = :code"
            ),
            {"roles": list(GRANTED_TO), "code": code},
        )


def downgrade() -> None:
    bind = op.get_bind()
    for code in PERMISSIONS:
        bind.execute(
            sa.text(
                "DELETE FROM role_permissions WHERE permission_id IN "
                "(SELECT id FROM permissions WHERE code = :code)"
            ),
            {"code": code},
        )
        bind.execute(sa.text("DELETE FROM permissions WHERE code = :code"), {"code": code})
    op.drop_index(
        op.f("ix_participant_project_links_project_moderator"),
        table_name="participant_project_links",
    )
    op.drop_constraint(
        op.f("fk_participant_project_links_added_by_moderator_id_users"),
        "participant_project_links",
        type_="foreignkey",
    )
    op.drop_column("participant_project_links", "added_by_moderator_id")
