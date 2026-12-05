"""No clipping (D-185): every project's audio rules allow 0 % clipping unless an admin set a limit

- project_audio_rules.max_clipping_pct: rules with no limit (empty) get 0, so the automatic check
  fails a recording with any clipped sample. A limit an admin already set is left as it is; an
  admin may still change it on the project's Audio rules page. New projects get 0 from the
  application (projects.service.DEFAULT_MAX_CLIPPING_PCT).

Going back changes nothing: which rules were empty before is not known after the upgrade, and 0
is a valid limit for the older code too.

Revision ID: 0049
Revises: 0048
Create Date: 2026-12-05 12:00:00
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0049"
down_revision: str | None = "0048"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("UPDATE project_audio_rules SET max_clipping_pct = 0 WHERE max_clipping_pct IS NULL")


def downgrade() -> None:
    pass
