import uuid
from datetime import UTC, datetime, timedelta

import httpx
import pytest
import sqlalchemy as sa
from fastapi import HTTPException
from test_reader import ingest

from lantern.db import engine
from lantern.db.schema import items, now, private_connections, users
from lantern.domain.windows import bounds
from lantern.jobs.worker import run_once
from lantern.security import telegram_session
from lantern.services import daily, private_telegram, reader, stories


def actor():
    with engine().connect() as db:
        return db.scalar(sa.select(users.c.id))


def configure(owner, channels=None):
    with engine().begin() as db:
        db.execute(
            private_connections.insert().values(
                owner_id=owner,
                enabled=True,
                status="ready",
                allowed_channels=channels or [{"id": 123, "name": "Synthetic private channel"}],
            )
        )


def messages(text="Synthetic confidential test report"):
    return [
        {"id": 10, "text": text, "published_at": now(), "original_url": "https://t.me/c/123/10"}
    ]


def test_private_owner_isolation_and_public_boundary(admin):
    _, public = ingest(admin)
    owner = actor()
    configure(owner)
    private_telegram.commit_batch(owner, 123, "Synthetic private channel", messages(), 10)
    page = admin.get("/api/v1/private-telegram/items").json()
    identity = page["items"][0]["id"]
    assert (
        admin.get("/api/v1/private-telegram/items/" + identity)
        .json()["text"]
        .startswith("Synthetic confidential")
    )
    assert admin.get("/api/v1/items").json()["total"] == 2
    assert len(admin.get("/api/v1/items", params={"q": "confidential"}).json()["items"]) == 1
    assert admin.get("/api/v1/items/" + identity).json()["visibility"] == "private"
    assert admin.get("/api/v1/dashboard").json()["total"] == 2
    assert admin.post("/api/v1/items/" + identity + "/summaries").status_code in {404, 409}
    assert (
        admin.post(
            "/api/v1/relationships",
            json={"left_id": identity, "right_id": public["id"], "relationship": "same_event"},
        ).status_code
        == 404
    )
    report = reader.create_briefing(owner, now() - timedelta(days=1), now())
    assert len(report["body"]["items"]) == 1
    assert "confidential" not in str(report["body"])
    daily.enqueue(owner, "UTC", "titles")
    assert run_once("daily_summary")
    assert all("confidential" not in str(b["body"]) for b in reader.briefing_list(owner))
    with engine().begin() as db:
        other = db.scalar(
            users.insert()
            .values(username="second", password_hash="synthetic", role="admin")
            .returning(users.c.id)
        )
    assert private_telegram.list_posts(other)["items"] == []
    for action in [
        lambda: private_telegram.detail(other, uuid.UUID(identity)),
        lambda: private_telegram.state(other, uuid.UUID(identity), {"saved": True}),
    ]:
        with pytest.raises(HTTPException) as exc:
            action()
        assert exc.value.status_code == 404


def test_private_pause_allowlist_and_checkpoint_fence(admin):
    owner = actor()
    configure(owner)
    private_telegram.commit_batch(owner, 123, "Fixture", messages(), 10)
    identity = private_telegram.list_posts(owner)["items"][0]["id"]
    private_telegram.toggle(owner, False)
    private_telegram.commit_batch(owner, 123, "Fixture", messages("Should not commit"), 20)
    assert private_telegram.detail(owner, identity)["text"] == "Synthetic confidential test report"
    private_telegram.toggle(owner, True)
    private_telegram.commit_batch(owner, 123, "Fixture", messages("Edited fixture"), 5)
    assert private_telegram.connection(owner)["checkpoints"]["123"] == 10
    assert private_telegram.detail(owner, identity)["text"] == "Edited fixture"
    assert len(private_telegram.list_posts(owner)["items"]) == 1
    with engine().begin() as db:
        db.execute(
            private_connections.update().values(
                enabled=False, status="revoked", allowed_channels=[]
            )
        )
    assert private_telegram.list_posts(owner)["items"] == []
    with pytest.raises(HTTPException):
        private_telegram.detail(owner, identity)
    with pytest.raises(HTTPException):
        private_telegram.state(owner, identity, {"saved": True})
    with pytest.raises(HTTPException):
        private_telegram.toggle(owner, True)


def test_session_ciphertext_is_owner_bound_and_removable(tmp_path, monkeypatch):
    monkeypatch.setenv("LANTERN_TELEGRAM_DIR", str(tmp_path))
    owner = uuid.uuid4()
    value = {"session": "synthetic-session-never-real", "api_hash": "synthetic-hash"}
    telegram_session.save(owner, value)
    assert telegram_session.load(owner) == value
    files = list(telegram_session.directory(owner).iterdir())
    assert all(b"synthetic-session" not in p.read_bytes() for p in files)
    telegram_session.remove(owner)
    assert list(telegram_session.directory(owner).iterdir()) == []
    with pytest.raises(ValueError):
        telegram_session.directory("../outside")


@pytest.mark.parametrize("mode,failure", [("auto", False), ("titles", False), ("auto", True)])
def test_title_digest_without_ai_or_when_server_fails(admin, monkeypatch, mode, failure):
    _, item = ingest(admin)
    monkeypatch.setattr(
        daily,
        "selection",
        lambda: {"provider": "lmstudio" if failure else "disabled", "model": "fixture"},
    )

    def offline(*args, **kwargs):
        raise httpx.ConnectError("synthetic unavailable")

    monkeypatch.setattr(daily, "request_json", offline)
    daily.enqueue(actor(), "Asia/Tehran", mode)
    assert run_once("daily_summary")
    report = reader.briefing_list(actor())[0]
    body = report["body"]
    assert body["kind"] == "title_digest" and body["provider"] == "none"
    assert len(body["points"]) == 1 and body["points"][0]["citation_ids"] == ["1"]
    assert body["prompt_version"] == "titles-v2"
    assert body["items"][0]["item_id"] == item["id"]
    assert body["items"][0]["publisher_names"] and body["items"][0]["excerpt"] == ""
    assert body["items"][0]["urls"] == ["https://example.org/report-1"]
    exported = admin.get("/api/v1/briefings/" + str(report["id"]) + "/export").text
    assert "https://example.org/report-1" in exported and "AI generated" not in exported


def test_daily_ai_failure_keeps_cve_sources(admin, monkeypatch):
    from datetime import timedelta

    from sqlalchemy.dialects.postgresql import insert

    from lantern.db.schema import cves

    stamped = now() - timedelta(minutes=5)
    with engine().begin() as db:
        db.execute(
            insert(cves).values(
                cve_id="CVE-2026-99001",
                published_at=stamped,
                modified_at=stamped,
                summary="Synthetic same-day CVE for failure fallback.",
                severity="high",
                cvss_score=8.0,
                cvss_version="3.1",
                nvd_url="https://nvd.nist.gov/vuln/detail/CVE-2026-99001",
                synced_at=stamped,
            )
        )
    monkeypatch.setattr(
        daily,
        "selection",
        lambda: {"provider": "lmstudio", "model": "fixture"},
    )
    monkeypatch.setattr(
        daily,
        "request_json",
        lambda *a, **k: (_ for _ in ()).throw(httpx.ConnectError("synthetic unavailable")),
    )
    daily.enqueue(actor(), "UTC")
    assert run_once("daily_summary")
    report = reader.briefing_list(actor())[0]
    body = report["body"]
    assert body["kind"] == "title_digest"
    assert any(item.get("cve_id") == "CVE-2026-99001" for item in body["items"])
    assert "could not be reached" in body["coverage"]
    assert any(point.get("source") == "catalog" for point in body["points"])
    assert any("CVE-2026-99001" in point["text"] for point in body["points"])


def test_global_story_pagination_and_filtered_representative(admin):
    _, first = ingest(admin)
    owner = actor()
    with engine().begin() as db:
        a = uuid.UUID(first["id"])
        b = db.scalar(
            items.insert()
            .values(
                canonical_url="https://example.org/b",
                title="Second synthetic report",
                text="Second",
                content_hash="b",
                last_seen_at=now(),
                first_seen_at=now() - timedelta(days=5),
                published_at=now(),
            )
            .returning(items.c.id)
        )
        c = db.scalar(
            items.insert()
            .values(
                canonical_url="https://example.org/c",
                title="Third separate event",
                text="Third",
                content_hash="c",
                last_seen_at=now(),
                first_seen_at=now(),
                published_at=now() - timedelta(days=1),
            )
            .returning(items.c.id)
        )
    stories.correct(owner, a, b, "same_event")
    first_page = reader.list_items(owner, limit=1, grouped=True)
    assert first_page["items"][0]["id"] == b
    assert first_page["items"][0]["story_size"] == 2 and first_page["total"] == 3
    second = reader.list_items(owner, limit=1, grouped=True, cursor=first_page["next_cursor"])
    assert second["items"][0]["id"] == c and second["next_cursor"] is None
    filtered = reader.list_items(owner, q="advisory", grouped=True)
    assert filtered["items"][0]["id"] == a and filtered["items"][0]["story_size"] == 2
    assert len(reader.list_items(owner, story=a)["items"]) == 2
    # A-B and B-C do not assert A-C is the same event.
    stories.correct(owner, b, c, "same_event")
    stories.correct(owner, a, c, "different")
    assert not any({a, b, c} <= set(group) for group in stories.groups(owner).values())


def test_today_is_local_midnight_and_publication_time(admin, monkeypatch):
    _, item = ingest(admin)
    reference = datetime(2026, 10, 30, 3, tzinfo=UTC)
    monkeypatch.setattr(reader, "now", lambda: reference)
    start, _ = bounds("today", "Asia/Tehran", reference)
    assert start == datetime(2026, 10, 29, 20, 30, tzinfo=UTC)
    with engine().begin() as db:
        db.execute(
            items.update().values(
                first_seen_at=reference - timedelta(days=2),
                published_at=reference - timedelta(seconds=1),
            )
        )
    assert len(reader.list_items(actor(), period="today", timezone="Asia/Tehran")["items"]) == 1
    assert len(reader.list_items(actor(), period="7d")["items"]) == 1
