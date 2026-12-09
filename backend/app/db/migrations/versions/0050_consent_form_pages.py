"""projects.consent_form_pages: the pages of a signed consent form (D-196)

- projects.consent_form_pages: 1 to 10; every project, existing ones too, gets 2 (the client's
  form has two pages). The camera then asks for a photo of each page in turn and the photos are
  joined into one PDF; a single photo is no longer taken as the whole form. A PDF is taken as
  before. Forms already on file are left as they are.

Revision ID: 0050
Revises: 0049
Create Date: 2026-12-09 12:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0050"
down_revision: str | None = "0049"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "projects",
        sa.Column("consent_form_pages", sa.SmallInteger(), server_default="2", nullable=False),
    )
    op.create_check_constraint(
        op.f("ck_projects_consent_form_pages_range"),
        "projects",
        "consent_form_pages BETWEEN 1 AND 10",
    )


def downgrade() -> None:
    op.drop_constraint(op.f("ck_projects_consent_form_pages_range"), "projects", type_="check")
    op.drop_column("projects", "consent_form_pages")
