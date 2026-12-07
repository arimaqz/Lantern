from datetime import timedelta

from fastapi.testclient import TestClient
from test_lantern import actor, configure, messages
from test_reader import ingest

from lantern.api.main import app
from lantern.config import settings
from lantern.db import engine
from lantern.db.schema import entries, items, now, private_connections, users
from lantern.security.auth import hasher
from lantern.services import private_telegram, reader, stories


def test_saved_report_note_without_collection(admin):
    _, item = ingest(admin)
    identity = item["id"]
    admin.patch(
        "/api/v1/items/" + identity + "/state",
        json={"saved": True, "note": "Review with the team"},
    )
    detail = admin.get("/api/v1/items/" + identity).json()
    assert detail["saved_note"] == "Review with the team"
    feed = admin.get("/api/v1/items", params={"saved": True}).json()["items"][0]
    assert feed["saved_note"] == "Review with the team"


def test_private_posts_share_stream_filters_save_and_pagination(admin):
    source, public = ingest(admin)
    owner = actor()
    configure(owner)
    private_telegram.commit_batch(owner, 123, "Synthetic private channel", messages(), 10)
    public_id = public["id"]
    page = admin.get("/api/v1/items", params={"limit": 1, "grouped": True}).json()
    assert page["total"] == 2
    private = page["items"][0]
    assert private["visibility"] == "private" and private["sources"][0]["source_type"] == "telegram"
    second = admin.get(
        "/api/v1/items", params={"limit": 1, "grouped": True, "cursor": page["next_cursor"]}
    ).json()
    assert second["items"][0]["id"] == public_id and second["next_cursor"] is None
    identity = private["id"]
    assert admin.get("/api/v1/items", params={"source_kind": "rss"}).json()["total"] == 1
    assert (
        admin.get("/api/v1/items", params={"source_kind": "telegram"}).json()["items"][0]["id"]
        == identity
    )
    assert admin.get("/api/v1/items", params={"source": source["id"]}).json()["total"] == 1
    assert (
        admin.get("/api/v1/items", params={"source": "private:123"}).json()["items"][0]["id"]
        == identity
    )
    assert admin.get("/api/v1/items", params={"source": "private:999"}).json()["total"] == 0
    assert admin.get("/api/v1/items", params={"source": "private:bad"}).status_code == 422
    detail = admin.get("/api/v1/items/" + identity).json()
    assert detail["visibility"] == "private" and detail["summary"] is None
    assert (
        admin.patch(
            "/api/v1/items/" + identity + "/state", json={"read": True, "saved": True}
        ).status_code
        == 200
    )
    assert admin.get("/api/v1/items", params={"saved": True}).json()["items"][0]["id"] == identity
    assert admin.get("/api/v1/items", params={"unread": True}).json()["items"][0]["id"] == public_id
    assert admin.get("/api/v1/dashboard").json()["saved"] == 1
    with engine().begin() as db:
        db.execute(
            items.update().values(
                first_seen_at=now() - timedelta(days=2), published_at=now() - timedelta(days=2)
            )
        )
    assert admin.get("/api/v1/items", params={"period": "today"}).json()["total"] == 1
    with engine().begin() as db:
        db.execute(private_connections.update().values(allowed_channels=[]))
    assert admin.get("/api/v1/items/" + identity).status_code == 404
    assert (
        admin.patch("/api/v1/items/" + identity + "/state", json={"saved": False}).status_code
        == 404
    )
    assert admin.get("/api/v1/items", params={"saved": True}).json()["total"] == 0
    assert admin.get("/api/v1/dashboard").json()["saved"] == 0


def test_other_admin_never_sees_private_rows_or_canonical_merges(admin):
    _, public = ingest(admin)
    owner = actor()
    configure(owner)
    private_telegram.commit_batch(owner, 123, "Synthetic private channel", messages(), 10)
    identity = admin.get("/api/v1/items", params={"source_kind": "telegram"}).json()["items"][0][
        "id"
    ]
    with engine().begin() as db:
        # Even identical original/canonical URLs cannot cross the storage boundary.
        db.execute(items.update().values(canonical_url="https://t.me/c/123/10"))
        db.execute(entries.update().values(original_url="https://t.me/c/123/10"))
        other = db.scalar(
            users.insert()
            .values(
                username="other-analyst",
                password_hash=hasher.hash("synthetic-password"),
                role="admin",
            )
            .returning(users.c.id)
        )
    assert admin.get("/api/v1/items").json()["total"] == 2
    assert (
        len(reader.create_briefing(owner, now() - timedelta(days=1), now())["body"]["items"]) == 1
    )
    assert stories.groups(owner) == {}
    with TestClient(app, base_url=settings().origin) as client:
        client.headers["origin"] = settings().origin
        logged = client.post(
            "/api/v1/auth/login",
            json={"username": "other-analyst", "password": "synthetic-password"},
        ).json()
        client.headers["x-csrf-token"] = logged["csrf_token"]
        assert client.get("/api/v1/items").json()["total"] == 1
        assert client.get("/api/v1/items", params={"q": "confidential"}).json()["items"] == []
        assert client.get("/api/v1/items", params={"source": "private:123"}).json()["items"] == []
        assert client.get("/api/v1/items/" + identity).status_code == 404
        assert (
            client.patch("/api/v1/items/" + identity + "/state", json={"read": True}).status_code
            == 404
        )
        assert client.get("/api/v1/dashboard").json()["total"] == 1
        assert client.get("/api/v1/private-telegram").json()["allowed_channels"] == []
    assert other != owner and public["id"] != identity
