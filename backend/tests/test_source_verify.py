import threading

import pytest

from lantern.jobs.worker import run_once, run_verify_batch


@pytest.fixture
def rss_source(admin):
    payload = {
        "name": "Verify RSS",
        "adapter_type": "rss",
        "url": "https://example.org/feed.xml",
    }
    response = admin.post("/api/v1/sources", json=payload)
    assert response.status_code == 201
    return response.json()


def test_verify_updates_health_without_ingest(admin, rss_source):
    xml = b"<rss><channel><item><title>Probe</title><link>https://example.org/a</link><description>x</description></item></channel></rss>"

    def fetcher(url, etag=None, modified=None):
        from lantern.ingestion.fetch import Response

        return Response(200, xml, {"content-type": "application/rss+xml", "etag": "v1"})

    job = admin.post("/api/v1/sources/" + rss_source["id"] + "/verify")
    assert job.status_code == 202
    assert run_once("verify", fetcher=fetcher)
    outcome = admin.get("/api/v1/jobs/" + job.json()["id"]).json()
    assert outcome["status"] == "succeeded"
    assert outcome["result"]["verified"] is True
    detail = admin.get("/api/v1/sources").json()
    row = next(s for s in detail if s["id"] == rss_source["id"])
    assert row["health"] == "healthy"
    assert admin.get("/api/v1/items").json()["items"] == []


def test_verify_failure_marks_unavailable(admin, rss_source):
    def fetcher(url, etag=None, modified=None):
        from lantern.ingestion.fetch import Response

        return Response(503, b"", {})

    job = admin.post("/api/v1/sources/" + rss_source["id"] + "/verify")
    assert run_once("verify", fetcher=fetcher)
    outcome = admin.get("/api/v1/jobs/" + job.json()["id"]).json()
    assert outcome["status"] == "failed"
    row = next(s for s in admin.get("/api/v1/sources").json() if s["id"] == rss_source["id"])
    assert row["health"] == "unavailable"


def test_verify_all_queues_enabled(admin, rss_source):
    bulk = admin.post("/api/v1/sources/verify", json={"source_ids": []})
    assert bulk.status_code == 202
    assert bulk.json()["queued"] >= 1


def test_verify_selection_queues_only_requested(admin, rss_source):
    other = admin.post(
        "/api/v1/sources",
        json={"name": "Other RSS", "adapter_type": "rss", "url": "https://example.org/other.xml"},
    )
    assert other.status_code == 201
    bulk = admin.post("/api/v1/sources/verify", json={"source_ids": [rss_source["id"]]})
    assert bulk.status_code == 202
    queued = {row["source_id"] for row in bulk.json()["jobs"]}
    assert rss_source["id"] in queued
    assert other.json()["id"] not in queued


def test_verify_batch_runs_together(admin):
    xml = b"<rss><channel><item><title>Probe</title><link>https://example.org/a</link><description>x</description></item></channel></rss>"
    for name in ("Parallel A", "Parallel B"):
        created = admin.post(
            "/api/v1/sources",
            json={
                "name": name,
                "adapter_type": "rss",
                "url": "https://example.org/" + name.replace(" ", "-") + ".xml",
            },
        )
        assert created.status_code == 201
        queued = admin.post("/api/v1/sources/" + created.json()["id"] + "/verify")
        assert queued.status_code == 202
    entered = threading.Barrier(2, timeout=5)

    def fetcher(url, etag=None, modified=None):
        from lantern.ingestion.fetch import Response

        entered.wait()
        return Response(200, xml, {"content-type": "application/rss+xml"})

    assert run_verify_batch(fetcher, workers=2) == 2
