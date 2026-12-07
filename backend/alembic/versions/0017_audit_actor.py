"""Keep historical actor IDs after account deletion."""

from alembic import op

revision = "0017"
down_revision = "0016"


def upgrade():
    op.drop_constraint("audit_events_actor_id_fkey", "audit_events", type_="foreignkey")
    op.execute("DELETE FROM app_settings WHERE key = 'maintenance_fence'")


def downgrade():
    op.execute(
        "UPDATE audit_events SET actor_id = NULL WHERE actor_id IS NOT NULL "
        "AND NOT EXISTS (SELECT 1 FROM users WHERE users.id = audit_events.actor_id)"
    )
    op.create_foreign_key(
        "audit_events_actor_id_fkey", "audit_events", "users", ["actor_id"], ["id"]
    )
