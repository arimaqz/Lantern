"""Per-account model prompts, and summary jobs that do not block another account."""

import sqlalchemy as sa

from alembic import op

revision = "0016"
down_revision = "0015"


def upgrade():
    op.execute(
        """
        CREATE TABLE user_ai_prompts (
            user_id uuid NOT NULL REFERENCES users (id) ON DELETE CASCADE,
            prompt_key text NOT NULL,
            body text NOT NULL,
            PRIMARY KEY (user_id, prompt_key),
            CONSTRAINT user_ai_prompts_key_check
                CHECK (prompt_key IN ('summary', 'daily', 'relationship')),
            CONSTRAINT user_ai_prompts_body_check
                CHECK (char_length(body) BETWEEN 1 AND 4000)
        )
        """
    )
    op.drop_index("ix_jobs_active_summary", table_name="jobs")
    op.create_index(
        "ix_jobs_active_summary",
        "jobs",
        ["owner_id", "item_id"],
        unique=True,
        postgresql_where=sa.text("kind = 'summary' AND status IN ('queued','running')"),
    )


def downgrade():
    raise RuntimeError("Restore an isolated verified backup")
