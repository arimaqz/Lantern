"""Collections, personal story corrections."""

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID

from alembic import op

revision = "0021"
down_revision = "0020"


def upgrade():
    op.create_table(
        "saved_collections",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "user_id",
            UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("name", sa.Text, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "char_length(name) BETWEEN 1 AND 120", name="saved_collections_name_len"
        ),
    )
    op.create_index("ix_saved_collections_user", "saved_collections", ["user_id"])

    op.create_table(
        "saved_collection_items",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "collection_id",
            UUID(as_uuid=True),
            sa.ForeignKey("saved_collections.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("item_id", UUID(as_uuid=True), sa.ForeignKey("items.id", ondelete="CASCADE")),
        sa.Column("cve_id", sa.Text),
        sa.Column("note", sa.Text, server_default="", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "(item_id IS NOT NULL AND cve_id IS NULL) OR (item_id IS NULL AND cve_id IS NOT NULL)",
            name="saved_collection_items_target_check",
        ),
        sa.CheckConstraint("char_length(note) <= 4000", name="saved_collection_items_note_len"),
        sa.UniqueConstraint("collection_id", "item_id", name="uq_collection_item"),
        sa.UniqueConstraint("collection_id", "cve_id", name="uq_collection_cve"),
    )
    op.create_index(
        "ix_saved_collection_items_collection", "saved_collection_items", ["collection_id"]
    )

    op.create_table(
        "user_story_solo",
        sa.Column(
            "user_id",
            UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column(
            "item_id",
            UUID(as_uuid=True),
            sa.ForeignKey("items.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_user_story_solo_item", "user_story_solo", ["item_id"])

    op.create_table(
        "user_story_merges",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "user_id",
            UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "item_id",
            UUID(as_uuid=True),
            sa.ForeignKey("items.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "anchor_item_id",
            UUID(as_uuid=True),
            sa.ForeignKey("items.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("user_id", "item_id", name="uq_user_story_merge_item"),
    )


def downgrade():
    raise RuntimeError("Restore an isolated verified backup")
