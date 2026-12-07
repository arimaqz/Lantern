"""Check migration head and database schema without modifying production data."""
from pathlib import Path

from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.script import ScriptDirectory

from lantern.db import engine
from lantern.db.schema import metadata

backend = Path(__file__).resolve().parents[1] / "backend"
config = Config(str(backend / "alembic.ini"))
config.set_main_option("script_location", str(backend / "alembic"))
head = ScriptDirectory.from_config(config).get_current_head()
with engine().connect() as connection:
    ctx = MigrationContext.configure(connection)
    if ctx.get_current_revision() != head:
        raise SystemExit("Database is not at migration head")
    diff = compare_metadata(ctx, metadata)
    if diff:
        raise SystemExit(f"Schema drift: {diff}")
print("Migration head and PostgreSQL schema agree.")
