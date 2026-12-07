import uuid
from datetime import timedelta
from pathlib import Path

import pytest
import sqlalchemy as sa
from alembic.config import Config
from sqlalchemy import create_engine

from alembic import command
from lantern.db import engine
from lantern.db.schema import (
    briefings,
    entries,
    items,
    metadata,
    now,
    private_connections,
    states,
    users,
)
from lantern.ingestion.fetch import Response
from lantern.jobs.worker import run_once
from lantern.security.auth import hasher
from lantern.services.backups import backup, current_schema_revision, replace_restore, restore


def test_web_snapshot_cannot_replace_private_telegram_state(admin, tmp_path):
    with engine().begin() as db:
        owner = db.scalar(sa.select(users.c.id))
        db.execute(private_connections.insert().values(owner_id=owner))
    target = tmp_path / "web.lantern"
    password = "synthetic-backup-passphrase"
    backup(engine(), target, password, web=True)
    with pytest.raises(ValueError, match="existing private Telegram data"):
        replace_restore(engine(), target.read_bytes(), password)
    with engine().connect() as db:
        assert db.scalar(sa.select(private_connections.c.owner_id)) == owner


def test_encrypted_backup_restore_and_empty_target_guard(admin, tmp_path, monkeypatch):
    source = admin.post(
        "/api/v1/sources", json={"name": "Backup fixture", "url": "https://example.org/feed"}
    ).json()
    admin.post(f"/api/v1/sources/{source['id']}/refresh")
    run_once(
        fetcher=lambda *_: Response(
            200,
            b"<rss><channel><item><guid>1</guid><title>Saved report</title><link>https://example.org/original</link><description>Synthetic backup test.</description></item></channel></rss>",
            {},
        )
    )
    item = admin.get("/api/v1/items").json()["items"][0]
    with engine().begin() as db:
        db.execute(items.update().values(published_at=now() - timedelta(minutes=1)))
    admin.patch(f"/api/v1/items/{item['id']}/state", json={"saved": True, "read": True})
    briefing = admin.post(
        "/api/v1/briefings",
        json={"start": (now() - timedelta(days=1)).isoformat(), "end": now().isoformat()},
    )
    assert briefing.status_code == 201
    assert briefing.json()["body"]["items"][0]["urls"] == ["https://example.org/original"]
    target = tmp_path / "snapshot.lantern"
    password = "synthetic-backup-passphrase"
    yt = admin.post(
        "/api/v1/sources",
        json={
            "name": "Backup YouTube",
            "adapter_type": "youtube",
            "url": "https://www.youtube.com/channel/UC0123456789abcdefghijkl",
        },
    ).json()
    assert yt["id"]
    result = backup(engine(), target, password)
    assert result["rows"] >= 2
    assert result["schema"] == current_schema_revision()
    assert b"testadmin" not in target.read_bytes()
    from lantern.services.backups import _expected_tables, _validate_backup_schema

    with pytest.raises(ValueError, match="incompatible"):
        _validate_backup_schema(
            {
                "format": 2,
                "schema": "0013",
                "tables": {name: [] for name in _expected_tables(None)},
            }
        )
    with pytest.raises(ValueError, match="authentication failed"):
        restore(engine(), target, "incorrect-synthetic-passphrase")
    with pytest.raises(ValueError, match="empty migrated"):
        restore(engine(), target, password)
    suffix = uuid.uuid4().hex
    name = "lantern_test_restore_" + suffix
    assert name.startswith("lantern_test_restore_") and suffix.isalnum()
    source_url = engine().url
    admin_engine = create_engine(source_url.set(database="postgres"), isolation_level="AUTOCOMMIT")
    with admin_engine.connect() as db:
        db.execute(sa.text(f'CREATE DATABASE "{name}"'))
    restored = create_engine(source_url.set(database=name))
    try:
        monkeypatch.setenv(
            "DATABASE_URL", source_url.set(database=name).render_as_string(hide_password=False)
        )
        command.upgrade(Config(str(Path(__file__).parents[1] / "alembic.ini")), "head")
        outcome = restore(restored, target, password)
        assert outcome["sessions_restored"] == 0
        with restored.connect() as db:
            user = db.execute(sa.select(users)).mappings().one()
            assert user["username"] == "testadmin"
            assert hasher.verify(user["password_hash"], "synthetic-test-password-only")
            assert db.scalar(sa.select(entries.c.original_url)) == "https://example.org/original"
            assert db.scalar(sa.select(states.c.saved)) is True
            assert db.scalar(sa.select(states.c.read)) is True
            assert db.scalar(sa.select(briefings.c.body))["items"][0]["urls"] == [
                "https://example.org/original"
            ]
            for table in metadata.sorted_tables:
                if table.name == "sessions":
                    assert db.scalar(sa.select(sa.func.count()).select_from(table)) == 0
    finally:
        restored.dispose()
        with admin_engine.connect().execution_options(isolation_level="AUTOCOMMIT") as db:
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
