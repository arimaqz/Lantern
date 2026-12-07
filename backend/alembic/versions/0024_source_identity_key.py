"""Persist source identity for fast duplicate checks."""

import sqlalchemy as sa

from alembic import op

revision = "0024"
down_revision = "0023"


def upgrade():
    op.add_column("sources", sa.Column("identity_key", sa.Text(), nullable=True))
    bind = op.get_bind()
    import sys
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from migration_identity import migration_identity_key

    rows = bind.execute(sa.text("SELECT id, url, adapter_type FROM sources")).mappings()
    for row in rows:
        key = migration_identity_key(row["url"], row["adapter_type"])
        bind.execute(
            sa.text("UPDATE sources SET identity_key = :key WHERE id = :id"),
            {"key": key, "id": row["id"]},
        )
    bind.execute(
        sa.text(
            """
            UPDATE sources AS loser
            SET archived = TRUE,
                enabled = FALSE,
                health = 'paused',
                safe_error_code = 'identity_alias_retired'
            FROM (
                SELECT id,
                       ROW_NUMBER() OVER (
                           PARTITION BY identity_key
                           ORDER BY id
                       ) AS rn
                FROM sources
                WHERE archived IS FALSE
            ) ranked
            WHERE loser.id = ranked.id
              AND ranked.rn > 1
            """
        )
    )
    op.alter_column("sources", "identity_key", nullable=False)
    op.create_index(
        "uq_sources_identity_key_active",
        "sources",
        ["identity_key"],
        unique=True,
        postgresql_where=sa.text("archived IS FALSE"),
    )


def downgrade():
    raise RuntimeError("Restore an isolated verified backup")
