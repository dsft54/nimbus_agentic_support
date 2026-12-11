"""Add LLM retry metrics to support requests.

Revision ID: c7f2a91d4e10
Revises: 28ed3407569d
"""
from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa

revision: str = "c7f2a91d4e10"
down_revision: str | Sequence[str] | None = "28ed3407569d"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "support_requests",
        sa.Column(
            "llm_retries",
            sa.Integer(),
            nullable=False,
            server_default="0",
        ),
    )


def downgrade() -> None:
    op.drop_column("support_requests", "llm_retries")
