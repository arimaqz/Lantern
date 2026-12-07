"""Remove vx-underground site adapter; default catalog replaces it."""

import sqlalchemy as sa

from alembic import op

revision = "0009"
down_revision = "0008"


def upgrade():
    op.execute(
        sa.text(
            "UPDATE sources SET archived = true, enabled = false, health = 'paused', "
            "safe_error_code = 'vx_removed' WHERE adapter_type = 'vx'"
        )
    )
    op.drop_constraint("sources_adapter_type_check", "sources", type_="check")
    op.create_check_constraint(
        "sources_adapter_type_check",
        "sources",
        "adapter_type IN ('rss','telegram','x')",
    )


def downgrade():
    raise RuntimeError("Restore an isolated verified backup")
