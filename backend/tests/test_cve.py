import json
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy.dialects.postgresql import insert
from test_reader import source as rss_source

from lantern.db import engine
from lantern.db.schema import cves, entries, items, now, sources
from lantern.domain.cve import cve_headline, parse_nvd_vulnerability, severity_from_score
from lantern.domain.cve_intelligence import is_registry_style_title
from lantern.jobs.cve_sync import _upsert_records, nvd_timestamp
from lantern.services.cve_mentions import sync_item_mentions


def test_nvd_timestamp_utc_zone():
    assert nvd_timestamp(datetime(2026, 1, 2, 3, 4, 5, tzinfo=UTC)).endswith("Z")


def test_registry_style_titles():
    assert is_registry_style_title("CVE-2026-124326")
    assert is_registry_style_title(
        "CVE-2026-124326 DataLinkDC Dinky Catalogue Upload CatalogueController.java path traversal"
    )
    assert not is_registry_style_title("Researchers warn of active exploitation of CVE-2026-124326")


def test_cve_headline_first_sentence():
    text = "Buffer overflow in ExampleOS. An attacker can execute code."
    assert cve_headline(text) == "Buffer overflow in ExampleOS."


def test_severity_mapping():
    assert severity_from_score(9.8) == "critical"
    assert severity_from_score(7.2) == "high"
    assert severity_from_score(5.0) == "medium"
    assert severity_from_score(2.0) == "low"
    assert severity_from_score(None) == "unknown"


def test_parse_nvd_fixture():
    payload = json.loads(
        (Path(__file__).parent / "fixtures" / "nvd_cve_page.json").read_text(encoding="utf-8")
    )
    record = parse_nvd_vulnerability(payload["vulnerabilities"][0])
    assert record is not None
    assert record.cve_id == "CVE-2024-1234"
    assert record.severity == "critical"
    assert record.cvss_score == 9.8
    assert "nvd.nist.gov" in record.nvd_url


def test_upsert_and_news_mention(admin):
    src = rss_source(admin)
    payload = json.loads(
        (Path(__file__).parent / "fixtures" / "nvd_cve_page.json").read_text(encoding="utf-8")
    )
    record = parse_nvd_vulnerability(payload["vulnerabilities"][0])
    assert record
    with engine().begin() as db:
        db.execute(sources.update().where(sources.c.id == src["id"]).values(cve_mentions=True))
        _upsert_records(db, [record])
        item_id = db.scalar(
            insert(items)
            .values(
                canonical_url="https://example.com/cve-story",
                title="Vendor warns about CVE-2024-1234 exploitation",
                text="Attackers actively exploit CVE-2024-1234.",
                content_hash="abc",
                published_at=datetime(2024, 6, 3, tzinfo=UTC),
                first_seen_at=now(),
                last_seen_at=now(),
            )
            .returning(items.c.id)
        )
        sync_item_mentions(db, item_id, "Vendor warns about CVE-2024-1234 exploitation", "text")
        db.execute(
            entries.insert().values(
                source_id=src["id"],
                item_id=item_id,
                external_key="cve-story-fixture",
                original_url="https://example.com/cve-story",
            )
        )

    listing = admin.get("/api/v1/cves?q=CVE-2024-1234&period=all")
    assert listing.status_code == 200
    body = listing.json()
    assert body["total"] == 1
    row = body["items"][0]
    assert row.get("title")
    assert row["in_news"] is True
    assert "Vendor warns" in row["news_titles"][0]
    mention = row["news_mentions"][0]
    assert mention["title"].startswith("Vendor warns")
    assert mention["original_url"].startswith("https://")
    assert mention["item_id"]


def test_cve_list_requires_auth(client):
    assert client.get("/api/v1/cves").status_code == 401


def test_severity_multi_filter(admin):
    with engine().begin() as db:
        db.execute(
            insert(cves).values(
                cve_id="CVE-2024-7001",
                published_at=datetime(2024, 5, 2, tzinfo=UTC),
                modified_at=datetime(2024, 5, 2, tzinfo=UTC),
                summary="Critical example.",
                severity="critical",
                cvss_score=9.0,
                cvss_version="3.1",
                nvd_url="https://nvd.nist.gov/vuln/detail/CVE-2024-7001",
                synced_at=now(),
            )
        )
        db.execute(
            insert(cves).values(
                cve_id="CVE-2024-7002",
                published_at=datetime(2024, 5, 3, tzinfo=UTC),
                modified_at=datetime(2024, 5, 3, tzinfo=UTC),
                summary="Low example.",
                severity="low",
                cvss_score=2.0,
                cvss_version="3.1",
                nvd_url="https://nvd.nist.gov/vuln/detail/CVE-2024-7002",
                synced_at=now(),
            )
        )
    both = admin.get("/api/v1/cves?period=all&severity=critical&severity=low")
    assert both.status_code == 200
    ids = {row["cve_id"] for row in both.json()["items"]}
    assert ids == {"CVE-2024-7001", "CVE-2024-7002"}
    medium_only = admin.get("/api/v1/cves?period=all&severity=medium&q=CVE-2024-7001")
    assert medium_only.json()["total"] == 0


def test_news_filter(admin):
    with engine().begin() as db:
        db.execute(
            insert(cves).values(
                cve_id="CVE-2024-9999",
                published_at=datetime(2024, 5, 1, tzinfo=UTC),
                modified_at=datetime(2024, 5, 1, tzinfo=UTC),
                summary="No news story yet.",
                severity="unknown",
                cvss_score=None,
                cvss_version=None,
                nvd_url="https://nvd.nist.gov/vuln/detail/CVE-2024-9999",
                synced_at=now(),
            )
        )
    missing = admin.get("/api/v1/cves?q=CVE-2024-9999&period=all&in_news=no")
    assert missing.json()["total"] == 1
    empty = admin.get("/api/v1/cves?q=CVE-2024-9999&period=all&in_news=yes")
    assert empty.json()["total"] == 0
