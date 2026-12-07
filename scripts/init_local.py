"""Initialize local roles and migrations; never prints credential values."""
import json
import os
from pathlib import Path
from urllib.parse import quote

import psycopg
from alembic import command
from alembic.config import Config
from psycopg import errors as pg_errors
from psycopg import sql

root = Path(__file__).resolve().parents[1]
secrets = json.loads((root / ".local/db-config.json").read_text())
base = f"postgresql://lantern_owner:{quote(secrets['owner'])}@127.0.0.1:55433"
database_name = "lantern"
with psycopg.connect(base + "/postgres", autocommit=True) as db:
    if not db.execute("SELECT 1 FROM pg_database WHERE datname=%s", (database_name,)).fetchone():
        try:
            db.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(database_name)))
        except pg_errors.DuplicateDatabase:
            pass
    if not db.execute("SELECT 1 FROM pg_roles WHERE rolname='lantern_runtime'").fetchone():
        db.execute(sql.SQL("CREATE ROLE lantern_runtime LOGIN PASSWORD {} NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION").format(sql.Literal(secrets["runtime"])))
os.environ["DATABASE_URL"] = base.replace("postgresql://", "postgresql+psycopg://") + "/lantern"
os.environ.pop("LANTERN_DATABASE_URL_FILE", None)
command.upgrade(Config(str(root / "backend/alembic.ini")), "head")
from lantern.db import engine
import sqlalchemy as sa
with engine().begin() as db:
    db.execute(sa.text("REVOKE CREATE ON SCHEMA public FROM PUBLIC"))
exec((root / "scripts/grant_runtime.py").read_text(), {"__name__":"__main__"})
runtime_url = f"postgresql+psycopg://lantern_runtime:{quote(secrets['runtime'])}@127.0.0.1:55433/lantern"
maintenance_url = base.replace("postgresql://", "postgresql+psycopg://") + "/lantern"
(root / ".local/runtime_url").write_text(runtime_url, encoding="utf-8")
(root / ".local/maintenance_url").write_text(maintenance_url, encoding="utf-8")
os.environ["LANTERN_DATABASE_URL_FILE"] = str(root / ".local/runtime_url")
os.environ["LANTERN_MAINTENANCE_DATABASE_URL_FILE"] = str(root / ".local/maintenance_url")
from lantern.config import settings
from lantern.services.default_sources import ensure_default_sources

settings.cache_clear()
from lantern.db import engine as runtime_engine, maintenance_engine

runtime_engine.cache_clear()
maintenance_engine.cache_clear()
with engine().begin() as db:
    added = ensure_default_sources(db)
print("Local PostgreSQL, migrations and restricted runtime role are ready.")
if added:
    print(f"Installed {added} default intelligence source(s).")
