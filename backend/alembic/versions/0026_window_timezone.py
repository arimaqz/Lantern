"""Per-account timezone for 24h, 7d, and 30d feed windows."""

import sqlalchemy as sa

from alembic import op

revision = "0026"
down_revision = "0025"


def upgrade():
    op.add_column(
        "user_profiles",
        sa.Column("window_timezone", sa.Text(), nullable=False, server_default="UTC"),
    )


def downgrade():
    op.drop_column("user_profiles", "window_timezone")
