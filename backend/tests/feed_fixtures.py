"""Shared feed setup for story and briefing tests."""

from lantern.ingestion.fetch import Response
from lantern.jobs.worker import run_once
from tests.test_reader import FEED, ingest


def two_posts(admin):
    _, one = ingest(admin)
    src = admin.post(
        "/api/v1/sources", json={"name": "Second", "url": "https://example.net/feed"}
    ).json()
    admin.post(f"/api/v1/sources/{src['id']}/refresh")
    run_once(
        fetcher=lambda *_: Response(
            200, FEED.replace(b"https://example.org/report-1", b"https://example.net/second"), {}
        )
    )
    two = next(i for i in admin.get("/api/v1/items").json()["items"] if i["id"] != one["id"])
    return one, two
