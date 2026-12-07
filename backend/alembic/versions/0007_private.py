"""Isolated owner-scoped private Telegram storage; public identities are unchanged."""

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB, UUID

from alembic import op

revision = "0007"
down_revision = "0006"


def upgrade():
    op.create_table(
        "private_telegram_connections",
        sa.Column("owner_id", UUID, sa.ForeignKey("users.id"), primary_key=True),
        sa.Column("enabled", sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column("status", sa.Text, nullable=False, server_default="setup_required"),
        sa.Column("allowed_channels", JSONB, nullable=False, server_default="[]"),
        sa.Column("checkpoints", JSONB, nullable=False, server_default="{}"),
        sa.Column("safe_error_code", sa.Text),
        sa.Column("last_check_at", sa.DateTime(timezone=True)),
    )
    op.create_table(
        "private_telegram_items",
        sa.Column("id", UUID, primary_key=True),
        sa.Column("owner_id", UUID, sa.ForeignKey("users.id"), nullable=False),
        sa.Column("channel_id", sa.BigInteger, nullable=False),
        sa.Column("message_id", sa.BigInteger, nullable=False),
        sa.Column("channel_name", sa.Text, nullable=False),
        sa.Column("original_url", sa.Text, nullable=False),
        sa.Column("title", sa.Text, nullable=False),
        sa.Column("text", sa.Text, nullable=False),
        sa.Column("content_hash", sa.Text, nullable=False),
        sa.Column("published_at", sa.DateTime(timezone=True)),
        sa.Column("first_seen_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("read", sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column("saved", sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column("summary", JSONB),
        sa.UniqueConstraint("owner_id", "channel_id", "message_id"),
    )
    op.create_index(
        "ix_private_items_owner_cursor",
        "private_telegram_items",
        ["owner_id", sa.text("first_seen_at DESC"), sa.text("id DESC")],
    )


def downgrade():
    raise RuntimeError("Restore an isolated verified backup")
