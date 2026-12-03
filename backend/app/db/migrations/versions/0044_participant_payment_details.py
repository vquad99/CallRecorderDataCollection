"""A participant's bank and UPI details (D-176)

- participants.payment_enc: the account holder's name, account number, IFSC code and UPI ID, as
  one encrypted value (participants/payment.py). Empty for everyone added before.
- projects.payment_details_required: the bank details or a UPI ID are needed for each person
  added to the project. On for every project; its admins can turn it off on the Rules tab.

Going back drops both columns, and with them every participant's bank and UPI details.

Revision ID: 0044
Revises: 0043
Create Date: 2026-12-04 10:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0044"
down_revision: str | None = "0043"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("participants", sa.Column("payment_enc", sa.Text(), nullable=True))
    op.add_column(
        "projects",
        sa.Column(
            "payment_details_required",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("true"),
        ),
    )


def downgrade() -> None:
    op.drop_column("projects", "payment_details_required")
    op.drop_column("participants", "payment_enc")
