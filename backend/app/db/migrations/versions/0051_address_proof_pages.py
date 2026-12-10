"""projects.address_proof_pages(_required): the pages of an address proof (D-200)

- projects.address_proof_pages: 1 to 10; every project, existing ones too, gets 2 (an ID card's
  front and back).
- projects.address_proof_pages_required: 1 to address_proof_pages; every project gets 1, so page 2
  is optional. The camera asks for each page in turn and offers to skip the optional ones; one
  photo goes as it is, several are joined into one PDF. Where more than one page is required, a
  single photo is refused (a PDF is taken). Address proofs already on file stay as they are.

Revision ID: 0051
Revises: 0050
Create Date: 2026-12-10 12:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0051"
down_revision: str | None = "0050"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "projects",
        sa.Column("address_proof_pages", sa.SmallInteger(), server_default="2", nullable=False),
    )
    op.add_column(
        "projects",
        sa.Column(
            "address_proof_pages_required", sa.SmallInteger(), server_default="1", nullable=False
        ),
    )
    op.create_check_constraint(
        op.f("ck_projects_address_proof_pages_range"),
        "projects",
        "address_proof_pages BETWEEN 1 AND 10",
    )
    op.create_check_constraint(
        op.f("ck_projects_address_proof_pages_required_range"),
        "projects",
        "address_proof_pages_required BETWEEN 1 AND address_proof_pages",
    )


def downgrade() -> None:
    op.drop_constraint(
        op.f("ck_projects_address_proof_pages_required_range"), "projects", type_="check"
    )
    op.drop_constraint(op.f("ck_projects_address_proof_pages_range"), "projects", type_="check")
    op.drop_column("projects", "address_proof_pages_required")
    op.drop_column("projects", "address_proof_pages")
