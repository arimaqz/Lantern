"""CISA Known Exploited Vulnerabilities catalog."""

import sqlalchemy as sa

from alembic import op

revision = "0018"
down_revision = "0017"


def upgrade():
    op.create_table(
        "cisa_kev",
        sa.Column("cve_id", sa.Text, primary_key=True),
        sa.Column("date_added", sa.DateTime(timezone=True), nullable=False),
        sa.Column("due_date", sa.Date, nullable=True),
        sa.Column("required_action", sa.Text, nullable=False),
        sa.Column("ransomware_use", sa.Text, nullable=True),
        sa.Column("vendor_project", sa.Text, nullable=True),
        sa.Column("product", sa.Text, nullable=True),
        sa.Column("vulnerability_name", sa.Text, nullable=True),
        sa.Column("short_description", sa.Text, nullable=False),
        sa.Column("source_url", sa.Text, nullable=False),
        sa.Column("synced_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "ransomware_use IS NULL OR ransomware_use IN ('known', 'unknown')",
            name="cisa_kev_ransomware_check",
        ),
        sa.CheckConstraint(
            "char_length(required_action) <= 4000",
            name="cisa_kev_action_len_check",
        ),
        sa.CheckConstraint(
            "char_length(short_description) <= 4000",
            name="cisa_kev_desc_len_check",
        ),
    )
    op.create_index(
        "ix_cisa_kev_date_added",
        "cisa_kev",
        [sa.text("date_added DESC"), sa.text("cve_id DESC")],
    )


def downgrade():
    raise RuntimeError("Restore an isolated verified backup")
