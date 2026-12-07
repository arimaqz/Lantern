"""Personal CVE watchlists and inbox."""

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB, UUID

from alembic import op

revision = "0020"
down_revision = "0019"


def upgrade():
    op.create_table(
        "watchlists",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "user_id",
            UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("name", sa.Text, nullable=False),
        sa.Column("enabled", sa.Boolean, nullable=False, server_default=sa.text("true")),
        sa.Column(
            "match_from",
            sa.DateTime(timezone=True),
            nullable=False,
        ),
        sa.Column("paused_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "char_length(name) BETWEEN 1 AND 120",
            name="watchlists_name_len_check",
        ),
    )
    op.create_index("ix_watchlists_user", "watchlists", ["user_id"])

    op.create_table(
        "watchlist_rules",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "watchlist_id",
            UUID(as_uuid=True),
            sa.ForeignKey("watchlists.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("rule_type", sa.Text, nullable=False),
        sa.Column("value", sa.Text, nullable=False),
        sa.Column("enabled", sa.Boolean, nullable=False, server_default=sa.text("true")),
        sa.CheckConstraint(
            "rule_type IN ('cve_id','vendor','product','keyword')",
            name="watchlist_rules_type_check",
        ),
        sa.CheckConstraint(
            "char_length(value) BETWEEN 1 AND 500",
            name="watchlist_rules_value_len_check",
        ),
    )
    op.create_index("ix_watchlist_rules_list", "watchlist_rules", ["watchlist_id"])
    op.create_unique_constraint(
        "uq_watchlist_rules_dedupe",
        "watchlist_rules",
        ["watchlist_id", "rule_type", "value"],
    )

    op.create_table(
        "watchlist_inbox",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "user_id",
            UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("dedupe_key", sa.Text, nullable=False),
        sa.Column("cve_id", sa.Text, nullable=True),
        sa.Column(
            "item_id",
            UUID(as_uuid=True),
            sa.ForeignKey("items.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("title", sa.Text, nullable=False),
        sa.Column("match_reasons", JSONB, nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("article_refs", JSONB, nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("read_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "(cve_id IS NOT NULL) OR (item_id IS NOT NULL)",
            name="watchlist_inbox_identity_check",
        ),
    )
    op.create_unique_constraint(
        "uq_watchlist_inbox_user_dedupe",
        "watchlist_inbox",
        ["user_id", "dedupe_key"],
    )
    op.create_index(
        "ix_watchlist_inbox_user_unread",
        "watchlist_inbox",
        ["user_id", "read_at", sa.text("created_at DESC")],
    )


def downgrade():
    raise RuntimeError("Restore an isolated verified backup")
