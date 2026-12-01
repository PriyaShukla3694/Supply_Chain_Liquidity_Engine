"""Add detail JSON column to forecasts.

Revision ID: b3e4f91a2d10
Revises: a7c91e2f4b60
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "b3e4f91a2d10"
down_revision = "a7c91e2f4b60"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "forecasts",
        sa.Column(
            "detail",
            sa.JSON().with_variant(postgresql.JSONB(), "postgresql"),
            nullable=True,
        ),
    )


def downgrade():
    op.drop_column("forecasts", "detail")
