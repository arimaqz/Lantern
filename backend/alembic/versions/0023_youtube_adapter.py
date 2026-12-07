"""Allow YouTube channel sources."""

from alembic import op

revision = "0023"
down_revision = "0022"


def upgrade():
    op.drop_constraint("sources_adapter_type_check", "sources", type_="check")
    op.create_check_constraint(
        "sources_adapter_type_check",
        "sources",
        "adapter_type IN ('rss','telegram','x','nvd','youtube')",
    )


def downgrade():
    raise RuntimeError("Restore an isolated verified backup")
