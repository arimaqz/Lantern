"""Publication-time and source entry lookup indexes."""

from alembic import op

revision = "0012"
down_revision = "0011"


def upgrade():
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_items_published_id "
        "ON items (published_at DESC NULLS LAST, id DESC)"
    )
    op.create_index("ix_source_entries_item_id", "source_entries", ["item_id"], unique=False)
    op.create_index(
        "ix_source_entries_item_source", "source_entries", ["item_id", "source_id"], unique=False
    )


def downgrade():
    raise RuntimeError("Restore an isolated verified backup")
