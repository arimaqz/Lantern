import asyncio
import http.client
import io
import threading
import time
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from test_lantern import actor, configure

from lantern.jobs import telegram_worker
from lantern.jobs.worker import run_once
from lantern.security import auth
from lantern.services import private_telegram


def test_malformed_response_marks_job_failed(admin, monkeypatch):
    source = admin.post(
        "/api/v1/sources", json={"name": "Malformed fixture", "url": "https://example.org/bad-feed"}
    ).json()
    admin.post(f"/api/v1/sources/{source['id']}/refresh")

    def broken_fetch(_url, *_args, **_kwargs):
        raise http.client.BadStatusLine("INVALID\r\n")

    import sqlalchemy as sa

    from lantern.db import engine
    from lantern.db.schema import jobs

    assert run_once("ingest", fetcher=broken_fetch) is True
    with engine().connect() as db:
        row = db.execute(sa.select(jobs).where(jobs.c.source_id == source["id"])).mappings().one()
    assert row["safe_error_code"] == "upstream_malformed_response"


def test_telegram_catch_up_covers_middle_backlog(admin, monkeypatch):
    pytest.importorskip("telethon")
    from lantern.db import engine
    from lantern.db.schema import now
    from lantern.db.schema import private_connections as connections

    owner = actor()
    configure(owner)
    channel = {"id": 123, "access_hash": 456, "name": "Backlog fixture"}
    with engine().begin() as db:
        db.execute(
            connections.update()
            .where(connections.c.owner_id == owner)
            .values(checkpoints={"123": 10})
        )

    class Client:
        def __init__(self, *args, **kwargs):
            pass

        async def connect(self):
            return None

        async def is_user_authorized(self):
            return True

        async def disconnect(self):
            return None

        async def __call__(self, request):
            return SimpleNamespace(link=f"https://t.me/c/123/{request.id}")

        async def iter_messages(self, peer, **kwargs):
            if kwargs.get("limit") == 1:
                yield SimpleNamespace(id=200, message="latest", date=now())
                return
            if kwargs.get("reverse"):
                start = kwargs.get("min_id", 0)
                for mid in range(start + 1, min(start + 51, 201)):
                    yield SimpleNamespace(id=mid, message=f"msg {mid}", date=now())
            else:
                for mid in range(181, 201):
                    yield SimpleNamespace(id=mid, message=f"recent {mid}", date=now())

    monkeypatch.setattr(
        telegram_worker,
        "load",
        lambda _owner: {
            "session": "",
            "api_id": 1,
            "api_hash": "x",
            "channels": [channel],
        },
    )
    asyncio.run(telegram_worker.collect(private_telegram.connection(owner), Client))
    message_ids = {
        int(item["original_url"].rsplit("/", 1)[-1])
        for item in private_telegram.list_posts(owner, limit=200)["items"]
    }
    assert any(61 <= mid <= 180 for mid in message_ids)
    assert {11, 60, 61, 120, 180, 200} <= message_ids


def test_login_concurrent_respects_limit(monkeypatch):
    started: list[int] = []
    lock = threading.Lock()

    class SlowHasher:
        def verify(self, _hash_value, _password):
            with lock:
                started.append(1)
            time.sleep(0.02)
            raise auth.VerificationError()

    monkeypatch.setattr(auth, "hasher", SlowHasher())
    statuses: list[int] = []

    def worker():
        try:
            auth.login("missing", "synthetic", "fixture-client")
        except HTTPException as exc:
            statuses.append(exc.status_code)

    threads = [threading.Thread(target=worker) for _ in range(12)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=30)
    assert statuses.count(429) >= 2
    assert len(started) <= 10


def test_import_route_accepts_large_multipart(admin, monkeypatch):
    from dataclasses import replace

    from lantern.config import settings as load_settings

    base = load_settings()
    monkeypatch.setattr(
        "lantern.services.imports.settings",
        lambda: replace(base, maintenance_elevated=True),
    )
    body = b"\x00" * 70_009
    response = admin.post(
        "/api/v1/imports/app",
        data={"passphrase": "synthetic-backup-passphrase", "confirm": "REPLACE"},
        files={"file": ("large.lantern", io.BytesIO(body), "application/octet-stream")},
    )
    assert response.status_code != 413
    payload = response.json()
    assert payload.get("code") != "request_too_large"
