"""Hide finished jobs from the per-user background jobs list."""

import sqlalchemy as sa

from alembic import op

revision = "0025"
down_revision = "0024"


def upgrade():
    op.create_table(
        "job_dismissals",
        sa.Column(
            "user_id",
            sa.Uuid(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "job_id",
            sa.Uuid(),
            sa.ForeignKey("jobs.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("dismissed_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("user_id", "job_id"),
    )


def downgrade():
    op.drop_table("job_dismissals")
