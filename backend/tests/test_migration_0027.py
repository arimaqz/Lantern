"""Upgrade 0026→0027 clears legacy sessions and adds auth_method."""

import secrets
import uuid
from pathlib import Path

import pytest
import sqlalchemy as sa
from alembic.config import Config

from alembic import command
from lantern.db import engine
from lantern.db.schema import now, sessions, users
from lantern.security.auth import digest, hasher
from lantern.testing.db_guard import assert_disposable_test_database


@pytest.fixture()
def at_revision_0026(monkeypatch):
    assert_disposable_test_database()
    source_url = engine().url
    name = "lantern_test_" + uuid.uuid4().hex
    admin_engine = sa.create_engine(
        source_url.set(database="postgres"), isolation_level="AUTOCOMMIT"
    )
    cfg = Config(str(Path(__file__).parents[1] / "alembic.ini"))
    with admin_engine.connect() as db:
        db.execute(sa.text(f'CREATE DATABASE "{name}"'))
    migrated = sa.create_engine(source_url.set(database=name))
    monkeypatch.setenv("DATABASE_URL", migrated.url.render_as_string(hide_password=False))
    from lantern.config import settings

    settings.cache_clear()
    engine.cache_clear()
    command.upgrade(cfg, "0026")
    try:
        yield migrated, cfg
    finally:
        migrated.dispose()
        with admin_engine.connect() as db:
            db.execute(sa.text(f'ALTER DATABASE "{name}" ALLOW_CONNECTIONS false'))
            db.execute(
                sa.text(
                    "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                    "WHERE datname = :name AND pid <> pg_backend_pid()"
                ),
                {"name": name},
            )
            db.execute(sa.text(f'DROP DATABASE "{name}"'))
        admin_engine.dispose()


def test_migration_clears_sessions_and_adds_auth_method(at_revision_0026):
    migrated, cfg = at_revision_0026
    password_hash = hasher.hash("synthetic-legacy-password")
    with migrated.begin() as db:
        user_id = db.scalar(
            users.insert()
            .values(username="legacy", password_hash=password_hash, role="admin", disabled=False)
            .returning(users.c.id)
        )
        current = now()
        db.execute(
            sessions.insert().values(
                id=uuid.uuid4(),
                user_id=user_id,
                token_hash=digest(secrets.token_urlsafe(32)),
                csrf_hash=digest(secrets.token_urlsafe(32)),
                expires_at=current,
                last_seen_at=current,
            )
        )
        assert db.scalar(sa.select(sa.func.count()).select_from(sessions)) == 1

    command.upgrade(cfg, "head")
    from lantern.config import settings

    settings.cache_clear()
    engine.cache_clear()
    with engine().connect() as db:
        assert db.scalar(sa.select(sa.func.count()).select_from(sessions)) == 0
        assert db.scalar(sa.select(users.c.username).where(users.c.id == user_id)) == "legacy"
        assert (
            db.scalar(
                sa.text(
                    "SELECT COUNT(*) FROM information_schema.columns "
                    "WHERE table_name = 'sessions' AND column_name = 'auth_method'"
                )
            )
            == 1
        )
