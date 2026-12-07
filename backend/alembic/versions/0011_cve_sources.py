"""NVD catalog source adapter and per-source CVE mention toggle."""

import sqlalchemy as sa

from alembic import op

revision = "0011"
down_revision = "0010"


def upgrade():
    op.add_column(
        "sources",
        sa.Column("cve_mentions", sa.Boolean, nullable=False, server_default=sa.true()),
    )
    op.drop_constraint("sources_adapter_type_check", "sources", type_="check")
    op.create_check_constraint(
        "sources_adapter_type_check",
        "sources",
        "adapter_type IN ('rss','telegram','x','nvd')",
    )


def downgrade():
    raise RuntimeError("Restore an isolated verified backup")
