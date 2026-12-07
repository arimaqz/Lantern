import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from email.utils import format_datetime

import pytest
import sqlalchemy as sa

from lantern.db import engine
from lantern.db.schema import entries, items, jobs, now, revisions, users
from lantern.ingestion.fetch import Response
from lantern.jobs.worker import claim, commit_ingest, run_once, schedule
from lantern.security.auth import hasher

FEED = b"<rss><channel><item><guid>report-1</guid><title>Security advisory for example software</title><link>https://example.org/report-1</link><description>A synthetic security report for testing. Administrators should review the original advisory and assess their own environment. No actual vulnerability is asserted here.</description></item></channel></rss>"

FEED = FEED.replace(
    b"</guid>", ("</guid><pubDate>" + format_datetime(now()) + "</pubDate>").encode()
)


def source(admin):
    result = admin.post(
        "/api/v1/sources", json={"name": "Fixture advisories", "url": "https://example.org/feed"}
    )
    assert result.status_code == 201, result.text
    return result.json()


def source_row(admin, source_id):
    return next(s for s in admin.get("/api/v1/sources").json() if s["id"] == source_id)


def test_ingest_429_parses_retry_after(admin):
    src = source(admin)
    admin.post(f"/api/v1/sources/{src['id']}/refresh")
    assert run_once(
        "ingest",
        fetcher=lambda *_: Response(429, b"", {"Retry-After": "90"}),
    )
    with engine().connect() as db:
        row = db.execute(sa.select(jobs).where(jobs.c.source_id == src["id"])).mappings().one()
    assert row["status"] == "queued"
    assert row["safe_error_code"] == "upstream_429"
    assert row["run_after"] >= now() + timedelta(seconds=80)


def ingest(admin):
    src = source(admin)
    queued = admin.post(f"/api/v1/sources/{src['id']}/refresh")
    assert queued.status_code == 202
    assert run_once(fetcher=lambda *_: Response(200, FEED, {"etag": '"v1"'}))
    return src, admin.get("/api/v1/items").json()["items"][0]


@pytest.mark.integration
def test_full_rss_reader_flow(admin):
    src, item = ingest(admin)
    detail = admin.get(f"/api/v1/items/{item['id']}").json()
    assert detail["sources"][0]["original_url"] == "https://example.org/report-1"
    assert detail["read"] is False
    assert (
        admin.patch(
            f"/api/v1/items/{item['id']}/state", json={"read": True, "saved": True}
        ).status_code
        == 200
    )
    assert len(admin.get("/api/v1/items?saved=true").json()["items"]) == 1
    assert admin.get("/api/v1/items?unread=true").json()["items"] == []
    assert len(admin.get("/api/v1/items?q=advisory").json()["items"]) == 1
    assert admin.get("/api/v1/items?q=unmatched").json()["items"] == []
    assert source_row(admin, src["id"])["health"] == "healthy"
    runs = admin.get(f"/api/v1/sources/{src['id']}/runs").json()
    assert runs["runs"][0]["inserted"] == 1
    assert admin.post(f"/api/v1/items/{item['id']}/summaries").status_code == 409


def test_replay_dedup_and_revisions(admin):
    src, item = ingest(admin)
    for body in [FEED, FEED.replace(b"A synthetic", b"An edited synthetic")]:
        admin.post(f"/api/v1/sources/{src['id']}/refresh")
        run_once(fetcher=lambda *_, body=body: Response(200, body, {}))
    with engine().connect() as db:
        assert db.scalar(sa.select(sa.func.count()).select_from(items)) == 1
        assert db.scalar(sa.select(sa.func.count()).select_from(entries)) == 1
        assert db.scalar(sa.select(sa.func.count()).select_from(revisions)) == 2


def test_id_reuse_does_not_advance_validators(admin):
    src, _ = ingest(admin)
    admin.post(f"/api/v1/sources/{src['id']}/refresh")
    run_once(
        fetcher=lambda *_: Response(
            200, FEED.replace(b"/report-1<", b"/other-report<"), {"etag": '"bad"'}
        )
    )
    row = source_row(admin, src["id"])
    assert row["etag"] == '"v1"'
    assert row["safe_error_code"] == "upstream_id_reused"
    assert admin.get("/api/v1/dashboard").json()["total"] == 1


@pytest.mark.parametrize(
    "status,health",
    [
        (304, "healthy"),
        (401, "auth_required"),
        (403, "unavailable"),
        (429, "rate_limited"),
        (500, "unavailable"),
    ],
)
def test_source_failures_and_304(admin, status, health):
    src = source(admin)
    admin.post(f"/api/v1/sources/{src['id']}/refresh")
    run_once(fetcher=lambda *_: Response(status, b"", {"retry-after": "1200"}))
    assert source_row(admin, src["id"])["health"] == health


def test_empty_feed_is_success(admin):
    src = source(admin)
    admin.post(f"/api/v1/sources/{src['id']}/refresh")
    run_once(fetcher=lambda *_: Response(200, b"<rss><channel/></rss>", {}))
    assert source_row(admin, src["id"])["health"] == "healthy"


def test_pause_fences_inflight_worker(admin):
    src = source(admin)
    admin.post(f"/api/v1/sources/{src['id']}/refresh")
    job = claim("ingest")
    result = admin.patch(
        f"/api/v1/sources/{src['id']}", json={"enabled": False, "config_version": 1}
    )
    assert result.status_code == 200
    commit_ingest(job, Response(200, FEED, {}))
    assert admin.get("/api/v1/dashboard").json()["total"] == 0
    assert admin.post(f"/api/v1/sources/{src['id']}/refresh").status_code == 409
    assert (
        admin.patch(
            f"/api/v1/sources/{src['id']}", json={"enabled": True, "config_version": 1}
        ).status_code
        == 409
    )
    assert (
        admin.patch(
            f"/api/v1/sources/{src['id']}", json={"enabled": True, "config_version": 2}
        ).status_code
        == 200
    )


def test_expired_lease_fences_old_commit(admin):
    src = source(admin)
    admin.post(f"/api/v1/sources/{src['id']}/refresh")
    old = claim("ingest")
    with engine().begin() as db:
        db.execute(
            jobs.update()
            .where(jobs.c.id == old["id"])
            .values(lease_expires_at=now() - timedelta(seconds=1))
        )
    new = claim("ingest")
    assert new["fence"] > old["fence"]
    commit_ingest(old, Response(200, FEED, {}))
    assert admin.get("/api/v1/dashboard").json()["total"] == 0
    commit_ingest(new, Response(200, FEED, {}))
    assert admin.get("/api/v1/dashboard").json()["total"] == 1


def test_concurrent_scheduler_and_claims(admin):
    source(admin)
    with ThreadPoolExecutor(max_workers=4) as pool:
        assert sum(pool.map(lambda _: schedule(), range(4))) == 1
        claimed = list(pool.map(lambda _: claim("ingest"), range(4)))
    assert len([j for j in claimed if j]) == 1


def test_manual_refresh_coalesces(admin):
    src = source(admin)
    first = admin.post(f"/api/v1/sources/{src['id']}/refresh").json()
    second = admin.post(f"/api/v1/sources/{src['id']}/refresh").json()
    assert first["id"] == second["id"]


def test_invalid_feed_rolls_back(admin):
    src = source(admin)
    admin.post(f"/api/v1/sources/{src['id']}/refresh")
    run_once(fetcher=lambda *_: Response(200, b"<rss>", {"etag": "invalid"}))
    assert source_row(admin, src["id"])["etag"] is None
    assert admin.get("/api/v1/dashboard").json()["total"] == 0


def test_briefing_citations_and_owner_scope(admin):
    _, item = ingest(admin)
    result = admin.post(
        "/api/v1/briefings",
        json={"start": (now() - timedelta(days=1)).isoformat(), "end": now().isoformat()},
    )
    assert result.status_code == 201, result.text
    value = result.json()
    assert value["body"]["items"][0]["item_id"] == item["id"]
    exported = admin.get(f"/api/v1/briefings/{value['id']}/export")
    assert exported.text.rstrip().endswith("[1] https://example.org/report-1")
    with engine().begin() as db:
        db.execute(
            users.insert().values(
                username="other",
                password_hash=hasher.hash("synthetic-test-password-only"),
                role="reader",
            )
        )
    response = admin.post(
        "/api/v1/auth/login", json={"username": "other", "password": "synthetic-test-password-only"}
    )
    admin.headers["x-csrf-token"] = response.json()["csrf_token"]
    assert admin.get(f"/api/v1/briefings/{value['id']}/export").status_code == 404
    assert admin.delete(f"/api/v1/briefings/{value['id']}").status_code == 404
    assert admin.get("/api/v1/items?saved=true").json()["items"] == []
    assert (
        admin.post(
            "/api/v1/sources", json={"name": "denied", "url": "https://example.org/denied"}
        ).status_code
        == 403
    )


def test_briefing_delete(admin):
    admin.post(
        "/api/v1/briefings",
        json={"start": (now() - timedelta(days=1)).isoformat(), "end": now().isoformat()},
    )
    identity = admin.get("/api/v1/briefings").json()[0]["id"]
    assert admin.delete(f"/api/v1/briefings/{identity}").status_code == 204
    assert admin.get("/api/v1/briefings").json() == []
    assert admin.delete(f"/api/v1/briefings/{identity}").status_code == 404


def test_bad_cursor_and_missing_items(admin):
    assert admin.get("/api/v1/items?cursor=bad").status_code == 422
    assert admin.get(f"/api/v1/items/{uuid.uuid4()}").status_code == 404


def test_duplicate_source(admin):
    source(admin)
    assert (
        admin.post(
            "/api/v1/sources", json={"name": "Duplicate", "url": "https://example.org/feed"}
        ).status_code
        == 409
    )
