"""Allow the Carbon, Pine, Slate, and Dusk theme pairs on a profile."""

from alembic import op

revision = "0015"
down_revision = "0014"


def upgrade():
    op.execute("ALTER TABLE user_profiles DROP CONSTRAINT user_profiles_theme_check")
    op.execute(
        """
        ALTER TABLE user_profiles ADD CONSTRAINT user_profiles_theme_check
        CHECK (theme IN (
            'dark', 'light', 'obsidian', 'parchment',
            'carbon', 'snow', 'pine', 'sage',
            'slate', 'fog', 'dusk', 'mist'
        ))
        """
    )


def downgrade():
    raise RuntimeError("Restore an isolated verified backup")
