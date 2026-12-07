import copy
import json
from datetime import UTC, datetime
from pathlib import Path

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import insert

from lantern.db import engine
from lantern.db.schema import cves, jobs
from lantern.domain.cve import CveRecord
from lantern.jobs.cve_sync import RESULTS_PER_PAGE, _upsert_records, queue_cve_sync
from lantern.jobs.worker import run_once
from lantern.services.cve_catalog import ensure_nvd_catalog_source


def _page_fixture() -> dict:
    return json.loads(
        (Path(__file__).parent / "fixtures" / "nvd_cve_page.json").read_text(encoding="utf-8")
    )


def _ensure_nvd_job():
    with engine().begin() as db:
        ensure_nvd_catalog_source(db)
    assert queue_cve_sync() == 1


def test_nvd_page_replay_rejected(monkeypatch):
    page = _page_fixture()
    page["startIndex"] = 99

    monkeypatch.setattr("lantern.jobs.cve_sync.fetch_page", lambda _params: page)
    _ensure_nvd_job()
    assert run_once("cve_sync") is True
    with engine().connect() as db:
        row = db.execute(sa.select(jobs).where(jobs.c.kind == "cve_sync")).mappings().one()
    assert row["safe_error_code"] == "invalid_nvd_page"


def test_nvd_duplicate_cve_per_page_rejected(monkeypatch):
    page = _page_fixture()
    duplicate = copy.deepcopy(page["vulnerabilities"][0])
    page["vulnerabilities"] = [page["vulnerabilities"][0], duplicate]
    page["totalResults"] = 2
    page["resultsPerPage"] = RESULTS_PER_PAGE

    monkeypatch.setattr("lantern.jobs.cve_sync.fetch_page", lambda _params: page)
    _ensure_nvd_job()
    assert run_once("cve_sync") is True
    with engine().connect() as db:
        row = db.execute(sa.select(jobs).where(jobs.c.kind == "cve_sync")).mappings().one()
    assert row["safe_error_code"] == "invalid_nvd_page"


def test_stale_nvd_record_not_overwritten():
    newer = datetime(2024, 6, 10, tzinfo=UTC)
    older = datetime(2024, 6, 1, tzinfo=UTC)
    with engine().begin() as db:
        db.execute(
            insert(cves).values(
                cve_id="CVE-2024-8888",
                published_at=older,
                modified_at=newer,
                summary="Kept summary",
                severity="high",
                cvss_score=7.5,
                cvss_version="3.1",
                nvd_url="https://nvd.nist.gov/vuln/detail/CVE-2024-8888",
                synced_at=datetime(2024, 6, 10, tzinfo=UTC),
            )
        )
        before = (
            db.execute(sa.select(cves).where(cves.c.cve_id == "CVE-2024-8888")).mappings().one()
        )
        replay = CveRecord(
            cve_id="CVE-2024-8888",
            published_at=older,
            modified_at=older,
            summary="Replay summary",
            severity="low",
            cvss_score=2.0,
            cvss_version="3.1",
            nvd_url="https://nvd.nist.gov/vuln/detail/CVE-2024-8888",
        )
        assert _upsert_records(db, [replay]) == 0
        after = db.execute(sa.select(cves).where(cves.c.cve_id == "CVE-2024-8888")).mappings().one()
    assert after["summary"] == before["summary"]
    assert after["modified_at"] == before["modified_at"]
    assert after["synced_at"] == before["synced_at"]
