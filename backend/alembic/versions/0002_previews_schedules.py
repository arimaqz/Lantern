"""Source previews, scheduled source digests and concurrent summary guard."""

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID

from alembic import op

revision = "0002"
down_revision = "0001"


def upgrade():
    op.create_table(
        "source_previews",
        sa.Column("id", UUID, primary_key=True),
        sa.Column("owner_id", UUID, sa.ForeignKey("users.id"), nullable=False),
        sa.Column("url", sa.Text, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "briefing_schedules",
        sa.Column("id", UUID, primary_key=True),
        sa.Column("owner_id", UUID, sa.ForeignKey("users.id"), nullable=False),
        sa.Column("frequency", sa.Text, nullable=False),
        sa.Column("timezone", sa.Text, nullable=False),
        sa.Column("hour", sa.Integer, nullable=False),
        sa.Column("minute", sa.Integer, nullable=False),
        sa.Column("enabled", sa.Boolean, nullable=False, server_default=sa.true()),
        sa.Column("next_due_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("frequency IN ('daily','weekly')"),
        sa.CheckConstraint("hour BETWEEN 0 AND 23"),
        sa.CheckConstraint("minute BETWEEN 0 AND 59"),
    )
    op.add_column("jobs", sa.Column("preview_id", UUID, sa.ForeignKey("source_previews.id")))
    op.add_column("jobs", sa.Column("schedule_id", UUID, sa.ForeignKey("briefing_schedules.id")))
    op.create_index(
        "ix_jobs_active_summary",
        "jobs",
        ["item_id"],
        unique=True,
        postgresql_where=sa.text("kind = 'summary' AND status IN ('queued','running')"),
    )


def downgrade():
    raise RuntimeError("Restore an isolated backup instead of destructive downgrade")
