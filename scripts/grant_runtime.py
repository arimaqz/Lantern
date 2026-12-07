import sqlalchemy as sa

from lantern.db import engine

with engine().begin() as db:
    db.execute(sa.text("GRANT USAGE ON SCHEMA public TO lantern_runtime"))
    db.execute(sa.text("GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO lantern_runtime"))
    db.execute(sa.text("REVOKE UPDATE, DELETE ON audit_events FROM lantern_runtime"))
    db.execute(sa.text("REVOKE ALL ON alembic_version FROM lantern_runtime"))
print("Runtime grants applied; migration and audit mutation permissions excluded.")
