import asyncio
from types import SimpleNamespace

import pytest
import sqlalchemy as sa
from test_lantern import actor, configure

from lantern.db import engine
from lantern.db.schema import items, now
from lantern.jobs import telegram_worker
from lantern.services import private_telegram


@pytest.mark.parametrize(
    "failure,status,enabled",
    [
        ("flood", "rate_limited", True),
        ("auth", "auth_required", False),
        ("channel", "access_revoked", False),
        ("offline", "unavailable", True),
        ("success", "healthy", True),
    ],
)
def test_optional_connector_contract_and_failures(admin, monkeypatch, failure, status, enabled):
    errors = pytest.importorskip("telethon.errors")
    owner = actor()
    configure(owner)
    monkeypatch.setattr(
        telegram_worker,
        "load",
        lambda owner: {
            "session": "",
            "api_id": 123,
            "api_hash": "synthetic",
            "channels": [{"id": 123, "access_hash": 456, "name": "Synthetic private channel"}],
        },
    )

    class Client:
        def __init__(self, *args, **kwargs):
            assert kwargs["flood_sleep_threshold"] == 0

        async def connect(self):
            if failure == "flood":
                raise errors.FloodWaitError(None, capture=90)
            if failure == "auth":
                raise errors.AuthKeyUnregisteredError(None)
            if failure == "channel":
                raise errors.ChannelPrivateError(None)
            if failure == "offline":
                raise OSError("synthetic offline")

        async def is_user_authorized(self):
            return True

        async def disconnect(self):
            pass

        async def __call__(self, request):
            return SimpleNamespace(link="https://t.me/c/123/10")

        async def iter_messages(self, *args, **kwargs):
            yield SimpleNamespace(id=10, message="Synthetic connector fixture", date=now())

    asyncio.run(telegram_worker.collect(private_telegram.connection(owner), Client))
    config = private_telegram.connection(owner)
    assert config["status"] == status and config["enabled"] == enabled
    if failure == "flood":
        from datetime import datetime

        assert (
            datetime.fromisoformat(config["checkpoints"]["retry_after"]) - now()
        ).total_seconds() > 85
    if failure == "success":
        assert (
            private_telegram.list_posts(owner)["items"][0]["title"] == "Synthetic connector fixture"
        )
        with engine().connect() as db:
            assert db.scalar(sa.select(sa.func.count()).select_from(items)) == 0
