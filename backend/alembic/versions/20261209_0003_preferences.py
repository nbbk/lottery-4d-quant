"""Persist application preferences and the administrator account."""

from alembic import op
import sqlalchemy as sa

revision = "20261209_0003"
down_revision = "20261117_0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "app_preferences",
        sa.Column("name", sa.String(32), primary_key=True),
        sa.Column("value", sa.JSON(), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("app_preferences")
