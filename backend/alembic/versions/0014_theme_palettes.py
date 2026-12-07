"""Allow the Obsidian and Parchment theme palettes on a profile."""

from alembic import op

revision = "0014"
down_revision = "0013"


def upgrade():
    op.execute("ALTER TABLE user_profiles DROP CONSTRAINT user_profiles_theme_check")
    op.execute(
        """
        ALTER TABLE user_profiles ADD CONSTRAINT user_profiles_theme_check
        CHECK (theme IN ('dark', 'light', 'obsidian', 'parchment'))
        """
    )


def downgrade():
    raise RuntimeError("Restore an isolated verified backup")
