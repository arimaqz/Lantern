"""Enable reviewed social source types and typed asynchronous previews."""

import sqlalchemy as sa

from alembic import op

revision = "0006"
down_revision = "0005"


def upgrade():
    op.drop_constraint("sources_adapter_type_check", "sources", type_="check")
    op.create_check_constraint(
        "sources_adapter_type_check", "sources", "adapter_type IN ('rss','telegram','x')"
    )
    op.add_column(
        "source_previews", sa.Column("adapter_type", sa.Text, nullable=False, server_default="rss")
    )


def downgrade():
    raise RuntimeError("Restore an isolated verified backup")
