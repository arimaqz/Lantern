"""Allow vx-underground metadata source adapter type."""

from alembic import op

revision = "0008"
down_revision = "0007"


def upgrade():
    op.drop_constraint("sources_adapter_type_check", "sources", type_="check")
    op.create_check_constraint(
        "sources_adapter_type_check",
        "sources",
        "adapter_type IN ('rss','telegram','x','vx')",
    )


def downgrade():
    raise RuntimeError("Restore an isolated verified backup")
