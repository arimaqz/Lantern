import json
from datetime import UTC, date, datetime
from pathlib import Path

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import insert

from lantern.db import engine
from lantern.db.schema import cisa_kev, jobs, now
from lantern.domain.content import PolicyError
from lantern.domain.cve import parse_nvd_vulnerability
from lantern.domain.kev import parse_kev_snapshot, snapshot_is_newer
from lantern.domain.windows import kev_date_bounds
from lantern.ingestion.fetch import Response
from lantern.jobs.cve_sync import _upsert_records
from lantern.jobs.kev_sync import MAX_ATTEMPTS, queue_kev_sync
from lantern.jobs.worker import run_once
from lantern.services import cve as cve_service


def _fixture() -> dict:
    return json.loads(
        (Path(__file__).parent / "fixtures" / "kev_catalog.json").read_text(encoding="utf-8")
    )


def _fake_fetch_response():
    return Response(
        200,
        json.dumps(_fixture()).encode(),
        {"etag": '"kev-fixture"', "last-modified": "Thu, 14 Mar 2026 12:00:00 GMT"},
    )


def test_parse_kev_snapshot_fixture():
    snap = parse_kev_snapshot(_fixture())
    assert snap.count == 3
    assert snap.catalog_version == "2026.03.14"
    ids = {r.cve_id for r in snap.records}
    assert "CVE-2012-0001" in ids
    assert snap.records[0].required_action
    assert isinstance(snap.records[0].date_added, date)


def test_snapshot_stale_rejected():
    snap = parse_kev_snapshot(_fixture())
    assert (
        snapshot_is_newer(
            catalog_version="2026.03.14",
            date_released=snap.date_released,
            previous_version="2026.03.15",
            previous_released="2026-03-16T00:00:00+00:00",
        )
        is False
    )


def test_kev_date_bounds_negative_and_positive_offset():
    # 2026-03-15 03:00 UTC is still 2026-03-14 in Los Angeles (UTC-7/8).
    ref = datetime(2026, 3, 15, 3, 0, tzinfo=UTC)
    start, end = kev_date_bounds("today", "America/Los_Angeles", ref)
    assert start == end == date(2026, 3, 14)

    tokyo_ref = datetime(2026, 3, 14, 20, 0, tzinfo=UTC)
    start_t, end_t = kev_date_bounds("today", "Asia/Tokyo", tokyo_ref)
    assert start_t == end_t == date(2026, 3, 15)


def test_queue_kev_sync_idempotent_after_success(monkeypatch):
    monkeypatch.setattr(
        "lantern.jobs.kev_sync.fetch_catalog", lambda **_kwargs: _fake_fetch_response()
    )

    assert queue_kev_sync() == 1
    assert run_once("kev_sync") is True
    assert queue_kev_sync() == 0
    assert queue_kev_sync() == 0

    with engine().connect() as db:
        tick_jobs = db.scalar(
            sa.select(sa.func.count())
            .select_from(jobs)
            .where(jobs.c.kind == "kev_sync", jobs.c.status == "succeeded")
        )
    assert tick_jobs == 1


def test_kev_worker_sync_and_list_merge(admin, monkeypatch):
    monkeypatch.setattr(
        "lantern.jobs.kev_sync.fetch_catalog", lambda **_kwargs: _fake_fetch_response()
    )

    assert queue_kev_sync() == 1
    assert run_once("kev_sync") is True

    nvd = json.loads(
        (Path(__file__).parent / "fixtures" / "nvd_cve_page.json").read_text(encoding="utf-8")
    )
    record = parse_nvd_vulnerability(nvd["vulnerabilities"][0])
    assert record and record.cve_id == "CVE-2024-1234"
    with engine().begin() as db:
        _upsert_records(db, [record])

    both = admin.get("/api/v1/cves?q=CVE-2024-1234&period=all&known_exploited=yes")
    assert both.status_code == 200
    row = both.json()["items"][0]
    assert row["known_exploited"] is True
    assert row["nvd_present"] is True
    assert row["kev_date_added"] == "2026-03-10"
    assert row["severity"] == "critical"

    kev_only = admin.get("/api/v1/cves?sort=kev_added&period=all&q=CVE-2012-0001")
    assert kev_only.status_code == 200
    old = kev_only.json()["items"][0]
    assert old["cve_id"] == "CVE-2012-0001"
    assert old["kev_date_added"] == "2026-03-14"
    assert old["nvd_present"] is False


def test_kev_today_filter_uses_viewer_calendar_day(admin, monkeypatch):
    monkeypatch.setattr(
        "lantern.jobs.kev_sync.fetch_catalog", lambda **_kwargs: _fake_fetch_response()
    )
    assert queue_kev_sync() == 1
    assert run_once("kev_sync")

    ref = datetime(2026, 3, 15, 3, 0, tzinfo=UTC)
    monkeypatch.setattr(cve_service, "now", lambda: ref)

    la_today = admin.get(
        "/api/v1/cves?sort=kev_added&period=today&timezone=America%2FLos_Angeles&limit=50"
    )
    assert la_today.status_code == 200
    la_ids = {item["cve_id"] for item in la_today.json()["items"]}
    assert "CVE-2012-0001" in la_ids
    assert "CVE-2024-1234" not in la_ids

    monkeypatch.setattr(cve_service, "now", lambda: datetime(2026, 3, 14, 20, 0, tzinfo=UTC))
    tokyo_today = admin.get(
        "/api/v1/cves?sort=kev_added&period=today&timezone=Asia%2FTokyo&limit=50"
    )
    assert tokyo_today.status_code == 200
    tokyo_ids = {item["cve_id"] for item in tokyo_today.json()["items"]}
    assert tokyo_ids == set()


def test_kev_304_preserves_snapshot(admin, monkeypatch):
    monkeypatch.setattr(
        "lantern.jobs.kev_sync.fetch_catalog", lambda **_kwargs: _fake_fetch_response()
    )
    assert queue_kev_sync() == 1
    assert run_once("kev_sync")

    with engine().connect() as db:
        before = db.scalar(sa.select(sa.func.count()).select_from(cisa_kev))

    def not_modified(*_args, **_kwargs):
        return Response(304, b"", {"etag": '"kev-fixture"'})

    monkeypatch.setattr("lantern.jobs.kev_sync.fetch_catalog", not_modified)
    with engine().begin() as db:
        db.execute(
            jobs.update()
            .where(jobs.c.kind == "kev_sync", jobs.c.status == "succeeded")
            .values(status="queued", finished_at=None)
        )
    assert run_once("kev_sync")

    with engine().connect() as db:
        after = db.scalar(sa.select(sa.func.count()).select_from(cisa_kev))
    assert before == after == 3

    status = admin.get("/api/v1/cves?period=all&sort=kev_added&limit=5")
    assert status.status_code == 200
    body = status.json()["sync"]
    kev_src = next(s for s in body["sources"] if s["id"] == "kev")
    assert kev_src["total"] == 3


def test_kev_retry_exhaustion_same_tick(monkeypatch):
    def fail(**_kwargs):
        raise PolicyError("upstream_503")

    monkeypatch.setattr("lantern.jobs.kev_sync.fetch_catalog", fail)
    assert queue_kev_sync() == 1
    for _ in range(MAX_ATTEMPTS):
        run_once("kev_sync")
    assert queue_kev_sync() == 0


def test_kev_upstream_error_preserves_catalog(admin, monkeypatch):
    monkeypatch.setattr(
        "lantern.jobs.kev_sync.fetch_catalog", lambda **_kwargs: _fake_fetch_response()
    )
    assert queue_kev_sync() == 1
    assert run_once("kev_sync")

    with engine().connect() as db:
        before = db.scalar(sa.select(sa.func.count()).select_from(cisa_kev))

    def fail(**_kwargs):
        raise PolicyError("upstream_503")

    monkeypatch.setattr("lantern.jobs.kev_sync.fetch_catalog", fail)
    with engine().begin() as db:
        db.execute(
            jobs.update()
            .where(jobs.c.kind == "kev_sync", jobs.c.status == "succeeded")
            .values(status="queued", finished_at=None, attempt_count=1)
        )
    run_once("kev_sync")

    with engine().connect() as db:
        after = db.scalar(sa.select(sa.func.count()).select_from(cisa_kev))
    assert before == after == 3


def test_kev_same_date_pagination(admin, monkeypatch):
    monkeypatch.setattr(
        "lantern.jobs.kev_sync.fetch_catalog", lambda **_kwargs: _fake_fetch_response()
    )
    assert queue_kev_sync() == 1
    assert run_once("kev_sync")
    with engine().begin() as db:
        db.execute(
            insert(cisa_kev).values(
                cve_id="CVE-2012-0002",
                date_added=date(2026, 3, 14),
                due_date=date(2026, 4, 15),
                required_action="Mitigate",
                ransomware_use="unknown",
                vendor_project="Example",
                product="ExampleOS",
                vulnerability_name="Example two",
                short_description="Second row sharing dateAdded",
                source_url="https://www.cisa.gov/known-exploited-vulnerabilities-catalog",
                synced_at=now(),
            )
        )

    page1 = admin.get("/api/v1/cves?sort=kev_added&period=all&limit=1")
    assert page1.status_code == 200
    first = page1.json()["items"][0]
    assert first["cve_id"] == "CVE-2012-0002"
    cursor = page1.json()["next_cursor"]
    page2 = admin.get(f"/api/v1/cves?sort=kev_added&period=all&limit=1&cursor={cursor}")
    assert page2.json()["items"][0]["cve_id"] == "CVE-2012-0001"


def test_catalog_sync_includes_nvd_and_kev(admin):
    sync = admin.get("/api/v1/catalog/sync")
    assert sync.status_code == 200
    sources = {row["id"] for row in sync.json()["sources"]}
    assert sources == {"nvd", "kev"}


def test_kev_unexpected_empty_catalog_degraded(admin, monkeypatch):
    monkeypatch.setattr(
        "lantern.jobs.kev_sync.fetch_catalog", lambda **_kwargs: _fake_fetch_response()
    )
    assert queue_kev_sync() == 1
    assert run_once("kev_sync")

    empty_payload = {
        **_fixture(),
        "vulnerabilities": [],
        "count": 0,
        "catalogVersion": "2026.03.99",
        "dateReleased": "2099-12-31T00:00:00.000Z",
    }

    def empty_catalog(**_kwargs):
        return Response(
            200,
            json.dumps(empty_payload).encode(),
            {"etag": '"kev-empty"', "last-modified": "Fri, 31 Dec 2099 00:00:00 GMT"},
        )

    monkeypatch.setattr("lantern.jobs.kev_sync.fetch_catalog", empty_catalog)
    with engine().begin() as db:
        db.execute(
            jobs.update()
            .where(jobs.c.kind == "kev_sync", jobs.c.status == "succeeded")
            .values(status="queued", finished_at=None, attempt_count=1)
        )
    assert run_once("kev_sync")

    with engine().connect() as db:
        rows = db.scalar(sa.select(sa.func.count()).select_from(cisa_kev))
    assert rows == 3
    status = admin.get("/api/v1/cves?period=all&sort=kev_added&limit=5")
    assert status.status_code == 200
    kev_src = next(s for s in status.json()["sync"]["sources"] if s["id"] == "kev")
    assert kev_src["health"] == "degraded"
    with engine().connect() as db:
        failed = db.execute(
            sa.select(jobs.c.safe_error_code)
            .where(jobs.c.kind == "kev_sync")
            .order_by(jobs.c.id.desc())
        ).scalar_one()
    assert failed == "unexpected_empty_kev_catalog"


def test_catalog_kev_refresh_queues_job(admin, monkeypatch):
    monkeypatch.setattr(
        "lantern.jobs.kev_sync.fetch_catalog", lambda **_kwargs: _fake_fetch_response()
    )
    queued = admin.post("/api/v1/catalog/kev/refresh")
    assert queued.status_code == 202
    assert run_once("kev_sync")
