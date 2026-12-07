"""Store CISA KEV dateAdded as calendar dates."""

import sqlalchemy as sa

from alembic import op

revision = "0019"
down_revision = "0018"


def upgrade():
    op.alter_column(
        "cisa_kev",
        "date_added",
        existing_type=sa.DateTime(timezone=True),
        type_=sa.Date(),
        postgresql_using="(date_added AT TIME ZONE 'UTC')::date",
        existing_nullable=False,
    )


def downgrade():
    raise RuntimeError("Restore an isolated verified backup")
