"""SQC: a second check of a random share of the recordings QC passes (D-178)

- role SQC with the permission sqc.review (only that role: an admin is not an SQC person), and
  what a QC Executive sees: projects, participants' codes, tasks, recordings, dashboard, notes.
- projects.sqc_percent (0 to 100, default 10 for every project): the share of QC passes picked
  at random for the SQC check; the rest are approved at the pass.
- projects.qc_final_approval (D-138) is dropped: the share replaces it (0 = QC pass approves).
- task status ADMIN_REVIEW becomes SQC_REVIEW: tasks waiting for an admin's approval now wait
  for the SQC, each with a history entry by the platform. Old history keeps ADMIN_REVIEW.

Going back: SQC_REVIEW tasks go back to ADMIN_REVIEW (with a history entry), the role, its
users' role rows and the permission are removed, qc_final_approval comes back as true where the
share was 0, and the share is dropped.

Revision ID: 0046
Revises: 0045
Create Date: 2026-12-04 12:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0046"
down_revision: str | None = "0045"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

PERMISSION = "sqc.review"
SQC_PERMISSIONS = (
    "projects.view",
    "participants.view",
    "tasks.view",
    "recordings.view",
    "sqc.review",
    "dashboard.view",
    "notes.view",
)
_BEFORE = (
    "'DRAFT', 'ASSIGNED', 'IN_PROGRESS', 'RECORDED', 'AUDIO_QC', 'ADMIN_REVIEW', 'APPROVED', "
    "'REJECTED', 'CANCELLED', 'ON_HOLD', 'CONSENT_FIX'"
)
_AFTER = _BEFORE.replace("'ADMIN_REVIEW'", "'SQC_REVIEW'")


def _task_statuses(statuses: str) -> None:
    op.drop_constraint(op.f("ck_tasks_status_allowed"), "tasks", type_="check")
    op.drop_constraint(op.f("ck_tasks_held_from_allowed"), "tasks", type_="check")
    op.create_check_constraint(op.f("ck_tasks_status_allowed"), "tasks", f"status IN ({statuses})")
    op.create_check_constraint(
        op.f("ck_tasks_held_from_allowed"),
        "tasks",
        f"held_from IS NULL OR held_from IN ({statuses})",
    )


def _move(old: str, new: str, note: str) -> None:
    """Every task in `old` moves to `new`, each with a history entry by the platform; a task on
    hold from `old` goes back to `new` when it is resumed."""
    op.execute(
        sa.text(
            "WITH moved AS ("
            " UPDATE tasks SET status = :new, updated_at = now() WHERE status = :old RETURNING id"
            ") INSERT INTO task_status_history"
            " (task_id, from_status, to_status, actor_id, reason_code, comment)"
            " SELECT id, :old, :new, NULL, NULL, :note FROM moved"
        ).bindparams(old=old, new=new, note=note)
    )
    op.execute(
        sa.text("UPDATE tasks SET held_from = :new WHERE held_from = :old").bindparams(
            old=old, new=new
        )
    )


def upgrade() -> None:
    bind = op.get_bind()
    bind.execute(sa.text("INSERT INTO roles (code, name) VALUES ('SQC', 'SQC')"))
    bind.execute(
        sa.text("INSERT INTO permissions (code, description) VALUES (:code, '')"),
        {"code": PERMISSION},
    )
    bind.execute(
        sa.text(
            "INSERT INTO role_permissions (role_id, permission_id) "
            "SELECT r.id, p.id FROM roles r, permissions p "
            "WHERE r.code = 'SQC' AND p.code = ANY(:codes)"
        ),
        {"codes": list(SQC_PERMISSIONS)},
    )
    op.add_column(
        "projects",
        sa.Column("sqc_percent", sa.SmallInteger(), server_default=sa.text("10"), nullable=False),
    )
    op.create_check_constraint(
        op.f("ck_projects_sqc_percent_range"), "projects", "sqc_percent BETWEEN 0 AND 100"
    )
    op.drop_column("projects", "qc_final_approval")
    # Both lists allowed while the rows move, then only the new one.
    _task_statuses(f"{_BEFORE}, 'SQC_REVIEW'")
    _move("ADMIN_REVIEW", "SQC_REVIEW", "Admin review replaced by the SQC check (D-178)")
    _task_statuses(_AFTER)


def downgrade() -> None:
    _task_statuses(f"{_BEFORE}, 'SQC_REVIEW'")
    _move("SQC_REVIEW", "ADMIN_REVIEW", "SQC check removed (going back from 0046): admin review")
    _task_statuses(_BEFORE)
    op.add_column(
        "projects",
        sa.Column(
            "qc_final_approval", sa.Boolean(), server_default=sa.text("false"), nullable=False
        ),
    )
    op.execute("UPDATE projects SET qc_final_approval = true WHERE sqc_percent = 0")
    op.drop_constraint(op.f("ck_projects_sqc_percent_range"), "projects", type_="check")
    op.drop_column("projects", "sqc_percent")
    bind = op.get_bind()
    bind.execute(
        sa.text("DELETE FROM user_roles WHERE role_id IN (SELECT id FROM roles WHERE code = 'SQC')")
    )
    bind.execute(
        sa.text(
            "DELETE FROM role_permissions WHERE role_id IN (SELECT id FROM roles WHERE code = 'SQC')"
            " OR permission_id IN (SELECT id FROM permissions WHERE code = :code)"
        ),
        {"code": PERMISSION},
    )
    bind.execute(sa.text("DELETE FROM permissions WHERE code = :code"), {"code": PERMISSION})
    bind.execute(sa.text("DELETE FROM roles WHERE code = 'SQC'"))
