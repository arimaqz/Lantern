"""Upgrade 0023→head archives colliding YouTube URL aliases."""

import uuid
from pathlib import Path

import pytest
import sqlalchemy as sa
from alembic.config import Config
from sqlalchemy import create_engine

from alembic import command
from lantern.db import engine
from lantern.db.schema import entries, items, now, sources
from lantern.testing.db_guard import assert_disposable_test_database


@pytest.fixture()
def at_revision_0023(monkeypatch):
    assert_disposable_test_database()
    source_url = engine().url
    name = "lantern_test_" + uuid.uuid4().hex
    admin_engine = create_engine(source_url.set(database="postgres"), isolation_level="AUTOCOMMIT")
    cfg = Config(str(Path(__file__).parents[1] / "alembic.ini"))
    with admin_engine.connect() as db:
        db.execute(sa.text(f'CREATE DATABASE "{name}"'))
    migrated = create_engine(source_url.set(database=name))
    monkeypatch.setenv("DATABASE_URL", migrated.url.render_as_string(hide_password=False))
    from lantern.config import settings

    settings.cache_clear()
    command.upgrade(cfg, "0023")
    try:
        yield migrated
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


def test_migration_archives_youtube_alias_duplicates(at_revision_0023):
    channel = "UCabcdefghijklmnopqrstuv"
    keep_url = f"https://www.youtube.com/channel/{channel}"
    alias_url = f"https://youtube.com/channel/{channel}"
    with at_revision_0023.begin() as db:
        keep_id = uuid.uuid4()
        alias_id = uuid.uuid4()
        due = now()
        for source_id, name, url, interval in (
            (keep_id, "Preferred", keep_url, 900),
            (alias_id, "Alias", alias_url, 1200),
        ):
            db.execute(
                sources.insert().values(
                    id=source_id,
                    name=name,
                    url=url,
                    adapter_type="youtube",
                    enabled=True,
                    archived=False,
                    config_version=1,
                    interval_seconds=interval,
                    health="healthy",
                    next_due_at=due,
                    failure_count=0,
                )
            )
        for source_id, suffix in ((keep_id, "keep"), (alias_id, "alias")):
            item_id = uuid.uuid4()
            db.execute(
                items.insert().values(
                    id=item_id,
                    title=f"Video {suffix}",
                    text=f"Description {suffix}",
                    canonical_url=f"https://www.youtube.com/watch?v={suffix}000000000",
                    content_hash=f"body-{suffix}",
                    first_seen_at=due,
                    last_seen_at=due,
                )
            )
            db.execute(
                entries.insert().values(
                    item_id=item_id,
                    source_id=source_id,
                    external_key=f"yt-{suffix}",
                    original_url=f"https://www.youtube.com/watch?v={suffix}000000000",
                )
            )
    cfg = Config(str(Path(__file__).parents[1] / "alembic.ini"))
    command.upgrade(cfg, "head")
    with at_revision_0023.connect() as db:
        rows = db.execute(
            sa.select(
                sources.c.id,
                sources.c.url,
                sources.c.archived,
                sources.c.safe_error_code,
            ).order_by(sources.c.archived, sources.c.url)
        ).all()
        active = [row for row in rows if not row.archived]
        archived = [row for row in rows if row.archived]
        assert len(active) == 1
        assert len(archived) == 1
        assert active[0].id == min(keep_id, alias_id)
        assert archived[0].safe_error_code == "identity_alias_retired"
        assert (
            db.scalar(
                sa.select(sa.func.count())
                .select_from(entries)
                .where(entries.c.source_id == alias_id)
            )
            == 1
        )
        assert (
            db.scalar(
                sa.select(sa.func.count())
                .select_from(entries)
                .where(entries.c.source_id == keep_id)
            )
            == 1
        )
