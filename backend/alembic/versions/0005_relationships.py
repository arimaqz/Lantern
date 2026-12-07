"""Revision-bound, owner-scoped relationship decisions; original posts retained."""

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID

from alembic import op

revision = "0005"
down_revision = "0004"


def upgrade():
    op.create_table(
        "item_relationships",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("owner_id", UUID, sa.ForeignKey("users.id"), nullable=False),
        sa.Column("left_id", UUID, sa.ForeignKey("items.id", ondelete="CASCADE"), nullable=False),
        sa.Column("right_id", UUID, sa.ForeignKey("items.id", ondelete="CASCADE"), nullable=False),
        sa.Column("left_hash", sa.Text, nullable=False),
        sa.Column("right_hash", sa.Text, nullable=False),
        sa.Column("relationship", sa.Text, nullable=False),
        sa.Column("confidence", sa.Float, nullable=False),
        sa.Column("method", sa.Text, nullable=False),
        sa.Column("model_id", sa.Text, nullable=False),
        sa.Column("prompt_version", sa.Text, nullable=False),
        sa.Column("manual", sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column("generated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("owner_id", "left_id", "right_id"),
        sa.CheckConstraint("left_id < right_id"),
        sa.CheckConstraint("relationship IN ('same_event','related','different','uncertain')"),
        sa.CheckConstraint("confidence BETWEEN 0 AND 1"),
    )


def downgrade():
    raise RuntimeError("Restore an isolated verified backup")
