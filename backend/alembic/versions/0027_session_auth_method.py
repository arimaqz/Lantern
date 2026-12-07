"""Tag how each session was issued; drop legacy sessions without a known method."""

import sqlalchemy as sa

from alembic import op

revision = "0027"
down_revision = "0026"


def upgrade():
    op.execute(sa.text("DELETE FROM sessions"))
    op.add_column(
        "sessions",
        sa.Column("auth_method", sa.Text(), nullable=False),
    )
    op.create_check_constraint(
        "sessions_auth_method_check",
        "sessions",
        "auth_method IN ('password', 'local_only')",
    )


def downgrade():
    op.drop_constraint("sessions_auth_method_check", "sessions", type_="check")
    op.drop_column("sessions", "auth_method")
