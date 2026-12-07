import json
from pathlib import Path

import pytest
import sqlalchemy as sa

from lantern.db import engine
from lantern.db.schema import items, revisions
from lantern.domain.content import PolicyError
from lantern.domain.social import normalize_source
from lantern.domain.youtube import (
    channel_id_from_url,
    feed_url,
    normalize_youtube_source,
    watch_url,
)
from lantern.ingestion.fetch import Response
from lantern.ingestion.social import parse_source
from lantern.ingestion.youtube import feed_title, parse
from lantern.jobs.worker import run_once
from lantern.services.watchlist_matching import run_matching

FIXTURE = Path(__file__).parent / "fixtures" / "youtube_channel.atom"
CHANNEL_ID = "UC0123456789abcdefghijkl"
FEED = feed_url(CHANNEL_ID)
CHANNEL_PAGE = f"https://www.youtube.com/channel/{CHANNEL_ID}"
FEED_BODY = FIXTURE.read_bytes()


def test_normalize_youtube_channel_url():
    assert normalize_youtube_source(CHANNEL_PAGE) == FEED
    assert normalize_source("youtube", FEED) == FEED


def test_normalize_rejects_handle_and_watch():
    with pytest.raises(PolicyError, match="youtube_handle_unsupported"):
        normalize_youtube_source("https://www.youtube.com/@security")
    with pytest.raises(PolicyError, match="youtube_url_unsupported"):
        normalize_youtube_source("https://www.youtube.com/watch?v=abcd1234efg")


def test_parse_fixture_feed():
    body = FIXTURE.read_bytes()
    assert feed_title(body) == "Fixture Security Channel"
    entries_list = parse(body)
    assert len(entries_list) == 2
    assert entries_list[0].key == "abcd1234efg"
    assert entries_list[0].url == watch_url("abcd1234efg")
    assert "CVE-2026-00001" in entries_list[0].text
    assert entries_list[1].text == ""


def test_rss_path_normalizes_youtube_watch_links():
    body = FIXTURE.read_bytes()
    entries_list = parse_source(body, "rss")
    assert entries_list[0].url == watch_url("abcd1234efg")
    assert entries_list[0].key == "abcd1234efg"


def test_duplicate_channel_identity():
    assert channel_id_from_url(FEED) == CHANNEL_ID
    assert channel_id_from_url(CHANNEL_PAGE) == CHANNEL_ID


def _youtube_source(admin, *, adapter_type: str = "youtube", url: str = CHANNEL_PAGE):
    result = admin.post(
        "/api/v1/sources",
        json={"name": "YouTube fixture", "adapter_type": adapter_type, "url": url},
    )
    assert result.status_code == 201, result.text
    return result.json()


def _ingest(admin, source_id, body: bytes = FEED_BODY, headers: dict | None = None):
    headers = headers or {"etag": '"yt-v1"'}
    admin.post(f"/api/v1/sources/{source_id}/refresh")
    assert run_once(fetcher=lambda *_: Response(200, body, headers))


def test_duplicate_youtube_and_rss_channel_conflict(admin):
    _youtube_source(admin)
    conflict = admin.post(
        "/api/v1/sources",
        json={"name": "Same channel RSS", "adapter_type": "rss", "url": FEED},
    )
    assert conflict.status_code == 409
    assert conflict.json()["code"] == "source_url_conflict"


def test_youtube_preview_reports_the_channel_title(admin):
    preview = admin.post(
        "/api/v1/source-previews",
        json={"name": "Preview", "adapter_type": "youtube", "url": CHANNEL_PAGE},
    )
    assert preview.status_code == 202
    assert run_once("preview", fetcher=lambda *_: Response(200, FEED_BODY, {}))
    job = admin.get(f"/api/v1/jobs/{preview.json()['id']}").json()
    assert job["status"] == "succeeded"
    assert job["result"]["channel_title"] == "Fixture Security Channel"


def test_youtube_ingest_preview_and_canonical_urls(admin):
    src = _youtube_source(admin, url=FEED)
    assert src["url"] == FEED
    _ingest(admin, src["id"])
    feed_items = admin.get("/api/v1/items", params={"source_kind": "youtube"}).json()["items"]
    assert len(feed_items) == 2
    detail = admin.get(f"/api/v1/items/{feed_items[0]['id']}").json()
    assert detail["sources"][0]["original_url"] == watch_url("abcd1234efg")
    assert detail["sources"][0]["source_type"] == "youtube"


def test_youtube_repoll_preserves_saved_state_and_revises(admin):
    src = _youtube_source(admin)
    _ingest(admin, src["id"])
    item = admin.get("/api/v1/items", params={"source_kind": "youtube"}).json()["items"][0]
    assert (
        admin.patch(
            f"/api/v1/items/{item['id']}/state", json={"read": True, "saved": True}
        ).status_code
        == 200
    )
    edited = FEED_BODY.replace(b"Patch Tuesday overview", b"Patch Tuesday overview (updated title)")
    _ingest(admin, src["id"], edited, {"etag": '"yt-v2"'})
    with engine().connect() as db:
        assert db.scalar(sa.select(sa.func.count()).select_from(items)) == 2
        assert db.scalar(sa.select(sa.func.count()).select_from(revisions)) >= 1
    detail = admin.get(f"/api/v1/items/{item['id']}").json()
    assert detail["saved"] is True
    assert "updated title" in detail["title"]


def test_rss_adapter_on_youtube_feed_dedupes_by_video_id(admin):
    src = admin.post(
        "/api/v1/sources",
        json={"name": "YT as RSS", "adapter_type": "rss", "url": CHANNEL_PAGE},
    ).json()
    assert src["url"] == FEED
    _ingest(admin, src["id"])
    _ingest(admin, src["id"], headers={"etag": '"yt-repeat"'})
    with engine().connect() as db:
        assert db.scalar(sa.select(sa.func.count()).select_from(items)) == 2
    detail = admin.get("/api/v1/items").json()["items"][0]
    assert detail["sources"][0]["original_url"] == watch_url("abcd1234efg")


def test_watchlist_matches_cve_in_youtube_description(admin):
    wl = admin.post("/api/v1/watchlists", json={"name": "Video CVE"})
    wl_id = wl.json()["id"]
    admin.post(
        f"/api/v1/watchlists/{wl_id}/rules",
        json={"rule_type": "cve_id", "value": "CVE-2026-00001"},
    )
    src = _youtube_source(admin)
    _ingest(admin, src["id"])
    assert run_matching() == 1
    inbox = admin.get("/api/v1/watchlist-inbox").json()
    assert inbox["unread"] == 1
    entry = inbox["items"][0]
    assert entry["item_id"]
    assert any("CVE-2026-00001" in reason["reason"] for reason in entry["match_reasons"])


def test_youtube_source_export_roundtrip(admin):
    _youtube_source(admin)
    export = admin.post("/api/v1/exports/sources", json={"groups": ["youtube"]})
    assert export.status_code == 200
    body = json.loads(export.content)
    assert any(row["url"] == FEED and row["adapter_type"] == "youtube" for row in body["sources"])
