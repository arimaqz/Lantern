"""Per-user profiles, separate from the shared workspace."""

from alembic import op

revision = "0013"
down_revision = "0012"


def upgrade():
    op.execute(
        """
        CREATE TABLE user_profiles (
            user_id uuid PRIMARY KEY REFERENCES users (id) ON DELETE CASCADE,
            display_name text NOT NULL,
            timezone text NOT NULL DEFAULT 'UTC',
            theme text NOT NULL DEFAULT 'dark',
            density text NOT NULL DEFAULT 'comfortable',
            feed_columns integer NOT NULL DEFAULT 1,
            group_stories boolean NOT NULL DEFAULT true,
            CONSTRAINT user_profiles_theme_check CHECK (theme IN ('dark', 'light')),
            CONSTRAINT user_profiles_density_check CHECK (density IN ('comfortable', 'compact')),
            CONSTRAINT user_profiles_columns_check CHECK (feed_columns BETWEEN 1 AND 3),
            CONSTRAINT user_profiles_name_check CHECK (char_length(display_name) BETWEEN 1 AND 80),
            CONSTRAINT user_profiles_timezone_check
                CHECK (char_length(timezone) BETWEEN 1 AND 100)
        )
        """
    )
    op.execute(
        """
        INSERT INTO user_profiles (user_id, display_name)
        SELECT id, username FROM users
        """
    )


def downgrade():
    raise RuntimeError("Restore an isolated verified backup")
