"""Unique summary generation identity."""

from alembic import op

revision = "0003"
down_revision = "0002"


def upgrade():
    op.create_index(
        "ix_summary_generation",
        "summaries",
        ["item_id", "input_hash", "provider", "model_id", "prompt_version"],
        unique=True,
    )


def downgrade():
    raise RuntimeError("Restore an isolated verified backup")
