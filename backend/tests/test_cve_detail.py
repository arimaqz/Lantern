import json
from pathlib import Path

from lantern.ingestion.fetch import Response
from lantern.jobs.kev_sync import queue_kev_sync
from lantern.jobs.worker import run_once


def _seed_kev(monkeypatch):
    fixture = json.loads(
        (Path(__file__).parent / "fixtures" / "kev_catalog.json").read_text(encoding="utf-8")
    )

    def ok(**_kwargs):
        return Response(
            200,
            json.dumps(fixture).encode(),
            {"etag": '"kev-fixture"', "last-modified": "Thu, 14 Mar 2026 12:00:00 GMT"},
        )

    monkeypatch.setattr("lantern.jobs.kev_sync.fetch_catalog", ok)
    assert queue_kev_sync() == 1
    assert run_once("kev_sync")


def test_cve_detail_kev_only(admin, monkeypatch):
    _seed_kev(monkeypatch)
    resp = admin.get("/api/v1/cves/CVE-2012-0001")
    assert resp.status_code == 200
    body = resp.json()
    assert body["known_exploited"] is True
    assert body["nvd_present"] is False
    assert body["kev_date_added"] == "2026-03-14"
    assert body["published_at"] is None


def test_cve_detail_unknown(admin):
    assert admin.get("/api/v1/cves/not-a-cve").status_code == 422
    assert admin.get("/api/v1/cves/CVE-9999-9999").status_code == 404


def test_exact_cve_available_when_filtered(admin, monkeypatch):
    _seed_kev(monkeypatch)
    resp = admin.get(
        "/api/v1/cves?q=CVE-2012-0001&period=today&timezone=Asia%2FTokyo&known_exploited=no"
    )
    assert resp.status_code == 200
    assert resp.json()["items"] == []
    assert resp.json()["exact_cve_available"] == "CVE-2012-0001"
