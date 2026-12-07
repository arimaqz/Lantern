import json
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy.dialects.postgresql import insert
from test_reader import source as rss_source

from lantern.db import engine
from lantern.db.schema import cisa_kev, entries, items, now, users
from lantern.ingestion.fetch import Response
from lantern.jobs.kev_sync import queue_kev_sync
from lantern.jobs.worker import run_once
from lantern.security.auth import hasher
from lantern.services.watchlist_matching import _merge_reasons, run_matching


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


def test_watchlist_preview_without_inbox(admin, monkeypatch):
    _seed_kev(monkeypatch)
    created = admin.post("/api/v1/watchlists", json={"name": "KEV watch"})
    assert created.status_code == 201
    wl_id = created.json()["id"]
    admin.post(
        f"/api/v1/watchlists/{wl_id}/rules",
        json={"rule_type": "cve_id", "value": "CVE-2012-0001"},
    )
    preview = admin.get(f"/api/v1/watchlists/{wl_id}/preview")
    assert preview.status_code == 200
    assert preview.json()["total"] >= 1
    assert run_matching() == 0
    inbox = admin.get("/api/v1/watchlist-inbox")
    assert inbox.json()["items"] == []


def test_watchlist_inbox_after_new_kev_row(admin, monkeypatch):
    _seed_kev(monkeypatch)
    created = admin.post("/api/v1/watchlists", json={"name": "Inbox"})
    wl_id = created.json()["id"]
    admin.post(
        f"/api/v1/watchlists/{wl_id}/rules",
        json={"rule_type": "cve_id", "value": "CVE-2099-0001"},
    )
    stamped = now()
    with engine().begin() as db:
        db.execute(
            insert(cisa_kev).values(
                cve_id="CVE-2099-0001",
                date_added=datetime(2099, 1, 1, tzinfo=UTC).date(),
                due_date=None,
                required_action="Patch",
                ransomware_use="unknown",
                vendor_project="Test",
                product="Widget",
                vulnerability_name="Synthetic",
                short_description="Synthetic row after watchlist enable",
                source_url="https://www.cisa.gov/known-exploited-vulnerabilities-catalog",
                synced_at=stamped,
            )
        )
    assert run_matching() == 1
    page = admin.get("/api/v1/watchlist-inbox")
    assert page.json()["unread"] == 1
    item = page.json()["items"][0]
    assert item["cve_id"] == "CVE-2099-0001"
    read = admin.post(f"/api/v1/watchlist-inbox/{item['id']}/read", json={"read": True})
    assert read.status_code == 200
    assert run_matching() == 0
    again = admin.get("/api/v1/watchlist-inbox?unread_only=true")
    assert again.json()["items"] == []


def test_watchlist_cross_user_denial(admin):
    password = "synthetic-test-password-only-2"
    with engine().begin() as db:
        db.execute(
            users.insert().values(
                username="testuser2", password_hash=hasher.hash(password), role="reader"
            )
        )
    wl = admin.post("/api/v1/watchlists", json={"name": "private"})
    assert wl.status_code == 201
    wl_id = wl.json()["id"]
    rule = admin.post(
        f"/api/v1/watchlists/{wl_id}/rules",
        json={"rule_type": "cve_id", "value": "CVE-2012-0001"},
    )
    assert rule.status_code == 200

    from fastapi.testclient import TestClient

    from lantern.api.main import app
    from lantern.config import settings

    with TestClient(
        app, base_url=__import__("os").environ.get("LANTERN_ORIGIN", "http://127.0.0.1:8080")
    ) as reader:
        reader.headers["origin"] = settings().origin
        login = reader.post(
            "/api/v1/auth/login", json={"username": "testuser2", "password": password}
        )
        assert login.status_code == 200
        reader.headers["x-csrf-token"] = login.json()["csrf_token"]
        assert reader.get(f"/api/v1/watchlists/{wl_id}/rules").status_code == 404
        assert reader.delete(f"/api/v1/watchlists/{wl_id}").status_code == 404


def test_watchlist_keyword_matches_article_without_cve(admin):
    src = rss_source(admin)
    stamped = now()
    with engine().begin() as db:
        item_id = db.scalar(
            insert(items)
            .values(
                canonical_url="https://example.com/unicorn-advisory",
                title="UnicornClip zero-day under active abuse",
                text="Researchers report active exploitation without a published CVE yet.",
                content_hash="watchlist-nocve",
                published_at=stamped,
                first_seen_at=stamped,
                last_seen_at=stamped,
            )
            .returning(items.c.id)
        )
        db.execute(
            entries.insert().values(
                source_id=src["id"],
                item_id=item_id,
                external_key="unicorn-advisory",
                original_url="https://example.com/unicorn-advisory",
            )
        )
    wl = admin.post("/api/v1/watchlists", json={"name": "Keywords"})
    wl_id = wl.json()["id"]
    admin.post(
        f"/api/v1/watchlists/{wl_id}/rules",
        json={"rule_type": "keyword", "value": "unicornclip"},
    )
    preview = admin.get(f"/api/v1/watchlists/{wl_id}/preview")
    assert preview.status_code == 200
    matches = preview.json()["matches"]
    article_hits = [
        m for m in matches if m.get("item_id") and "unicorn" in m.get("title", "").lower()
    ]
    assert article_hits
    assert all("cve_id" not in m for m in article_hits)


def test_watchlist_keyword_treats_percent_as_literal(admin, monkeypatch):
    _seed_kev(monkeypatch)
    with engine().begin() as db:
        db.execute(
            cisa_kev.update()
            .where(cisa_kev.c.cve_id == "CVE-2012-0001")
            .values(short_description="Apply 100% memory patch immediately")
        )
        db.execute(
            insert(cisa_kev).values(
                cve_id="CVE-2099-0099",
                date_added=datetime(2099, 1, 2, tzinfo=UTC).date(),
                due_date=None,
                required_action="Patch",
                ransomware_use="unknown",
                vendor_project="Percent",
                product="Widget",
                vulnerability_name="Wildcard bait",
                short_description="Apply 100X memory patch immediately",
                source_url="https://www.cisa.gov/known-exploited-vulnerabilities-catalog",
                synced_at=now(),
            )
        )
    wl = admin.post("/api/v1/watchlists", json={"name": "Literal"})
    wl_id = wl.json()["id"]
    admin.post(
        f"/api/v1/watchlists/{wl_id}/rules",
        json={"rule_type": "keyword", "value": "100%"},
    )
    preview = admin.get(f"/api/v1/watchlists/{wl_id}/preview")
    cve_ids = {row.get("cve_id") for row in preview.json()["matches"]}
    assert "CVE-2012-0001" in cve_ids
    assert "CVE-2099-0099" not in cve_ids


def test_merge_reasons_keeps_overlapping_rule_explanations():
    existing = [
        {
            "watchlist_id": "a",
            "rule_id": "1",
            "field": "keyword",
            "reason": "Matched keyword in article title or description",
        }
    ]
    incoming = [
        {
            "watchlist_id": "a",
            "rule_id": "2",
            "field": "keyword",
            "reason": "Matched keyword in CISA KEV description",
        }
    ]
    merged = _merge_reasons(existing, incoming)
    assert len(merged) == 2
    assert merged[0]["rule_id"] == "1"
    assert merged[1]["rule_id"] == "2"


def test_duplicate_rule_rejected(admin, monkeypatch):
    _seed_kev(monkeypatch)
    wl = admin.post("/api/v1/watchlists", json={"name": "rules"})
    wl_id = wl.json()["id"]
    body = {"rule_type": "cve_id", "value": "CVE-2012-0001"}
    assert admin.post(f"/api/v1/watchlists/{wl_id}/rules", json=body).status_code == 200
    assert admin.post(f"/api/v1/watchlists/{wl_id}/rules", json=body).status_code == 409
