"""More of a problem is news (D-167)

- operation_alerts.emailed_count (0): the count the last email told, lowered when the count falls.
  A count above it is emailed again (at most once an hour), so a new failure is not hidden behind
  an older one of the same kind. Problems already emailed count as told at their present count, so
  the first look after this release sends nothing new.

Going back drops the column.

Revision ID: 0041
Revises: 0040
Create Date: 2026-12-02 10:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0041"
down_revision: str | None = "0040"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "operation_alerts",
        sa.Column("emailed_count", sa.Integer(), server_default="0", nullable=False),
    )
    op.execute(
        "UPDATE operation_alerts SET emailed_count = count WHERE last_emailed_at IS NOT NULL"
    )


def downgrade() -> None:
    op.drop_column("operation_alerts", "emailed_count")
