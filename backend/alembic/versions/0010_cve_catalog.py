"""Published CVE catalog and news mention links."""

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import TSVECTOR

from alembic import op

revision = "0010"
down_revision = "0009"


def upgrade():
    op.create_table(
        "cves",
        sa.Column("cve_id", sa.Text, primary_key=True),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("modified_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("summary", sa.Text, nullable=False),
        sa.Column("severity", sa.Text, nullable=False),
        sa.Column("cvss_score", sa.Numeric(4, 1)),
        sa.Column("cvss_version", sa.Text),
        sa.Column("nvd_url", sa.Text, nullable=False),
        sa.Column("synced_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "search_vector",
            TSVECTOR,
            sa.Computed(
                "to_tsvector('simple', coalesce(cve_id,'') || ' ' || coalesce(summary,''))",
                persisted=True,
            ),
        ),
        sa.CheckConstraint(
            "severity IN ('critical','high','medium','low','unknown')",
            name="cves_severity_check",
        ),
        sa.CheckConstraint("char_length(summary) <= 8000", name="cves_summary_len_check"),
    )
    op.create_index("ix_cves_search", "cves", ["search_vector"], postgresql_using="gin")
    op.create_index(
        "ix_cves_published",
        "cves",
        [sa.text("published_at DESC"), sa.text("cve_id DESC")],
    )
    op.create_table(
        "item_cve_mentions",
        sa.Column(
            "item_id", sa.Uuid, sa.ForeignKey("items.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("cve_id", sa.Text, nullable=False),
        sa.PrimaryKeyConstraint("item_id", "cve_id"),
    )
    op.create_index("ix_item_cve_mentions_cve", "item_cve_mentions", ["cve_id"])


def downgrade():
    raise RuntimeError("Restore an isolated verified backup")
