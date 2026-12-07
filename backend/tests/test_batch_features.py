import json
import uuid
from datetime import timedelta
from unittest.mock import patch

import httpx
import pytest
import sqlalchemy as sa

from lantern.ai.providers import generate
from lantern.ai.relationships import classify
from lantern.db import engine
from lantern.db.schema import entries, items, users
from lantern.ingestion.fetch import Response
from lantern.jobs.worker import claim, run_once
from lantern.services import daily, scheduling, stories
from tests.feed_fixtures import two_posts
from tests.test_reader import FEED, ingest


def actor():
    with engine().connect() as db:
        return db.scalar(sa.select(users.c.id))


def test_cancel_preview_fences_inflight_result_and_cannot_cancel_ingestion(admin):
    queued = admin.post(
        "/api/v1/source-previews", json={"name": "Test", "url": "https://example.org/feed"}
    ).json()

    def fetcher(*_):
        result = admin.post(f"/api/v1/jobs/{queued['id']}/cancel")
        assert result.status_code == 200
        assert result.json()["status"] == "cancelled"
        return Response(200, FEED, {})

    assert run_once("preview", fetcher=fetcher)
    job = admin.get(f"/api/v1/jobs/{queued['id']}").json()
    assert job["status"] == "cancelled" and job["result"] is None
    assert not run_once("preview", fetcher=fetcher)
    src = admin.post(
        "/api/v1/sources", json={"name": "Test", "url": "https://example.org/feed"}
    ).json()
    refresh = admin.post(f"/api/v1/sources/{src['id']}/refresh").json()
    assert admin.post(f"/api/v1/jobs/{refresh['id']}/cancel").status_code == 404


def test_cancel_preview_ownership(admin):
    queued = scheduling.preview_source("https://example.org/feed", actor())
    with pytest.raises(Exception) as error:
        scheduling.cancel_preview(queued["id"], uuid.uuid4(), False)
    assert error.value.status_code == 404


@pytest.mark.parametrize(
    "url,kind",
    [
        ("https://t.me/example/1", "telegram"),
        ("https://x.com/example/status/1", "x"),
        ("https://example.org/post", "rss"),
        ("https://WWW.X.COM:443/example/status/1", "x"),
    ],
)
def test_post_type_badges_and_composable_filter(admin, url, kind):
    _, item = ingest(admin)
    with engine().begin() as db:
        db.execute(entries.update().values(original_url=url))
    row = admin.get(
        "/api/v1/items", params={"source_kind": kind, "q": "advisory", "unread": True}
    ).json()["items"][0]
    assert row["sources"][0]["source_type"] == kind
    assert admin.get(f"/api/v1/items/{item['id']}").json()["sources"][0]["source_type"] == kind
    other = "x" if kind != "x" else "telegram"
    assert admin.get("/api/v1/items", params={"source_kind": other}).json()["items"] == []


def test_lmstudio_schema_and_complete_json_parser_compatibility(monkeypatch):
    body = {"overview": "Synthetic summary.", "key_points": [], "uncertainties": []}
    seen = []

    def handler(request):
        payload = json.loads(request.content)
        assert payload["response_format"]["type"] == "json_schema"
        assert payload["response_format"]["json_schema"]["schema"]["additionalProperties"] is False
        assert payload["tool_choice"] == "none" and "tools" not in payload
        seen.append(payload)
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {"content": "", "reasoning_content": json.dumps(body)},
                        "finish_reason": "stop",
                    }
                ]
            },
        )

    real = httpx.Client
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://unused@localhost/unused")
    with patch(
        "lantern.ai.providers.httpx.Client",
        side_effect=lambda **kw: real(transport=httpx.MockTransport(handler), **kw),
    ):
        assert generate("Fixture", "Synthetic article. " * 8, "lmstudio", "fixture") == body
    assert len(seen) == 1


def test_reject_arbitrary_reasoning_and_truncated_output():
    real = httpx.Client
    for content, reason in [('I considered this. {"overview":"fake"}', "stop"), ("{}", "length")]:

        def handler(request, content=content, reason=reason):
            return httpx.Response(
                200,
                json={
                    "choices": [
                        {
                            "message": {"content": "", "reasoning_content": content},
                            "finish_reason": reason,
                        }
                    ]
                },
            )

        with patch(
            "lantern.ai.providers.httpx.Client",
            side_effect=lambda **kw: real(transport=httpx.MockTransport(handler), **kw),
        ):
            with pytest.raises(ValueError):
                generate("Fixture", "Synthetic article. " * 8, "lmstudio", "fixture")


def test_daily_summary_accepts_iso_day_in_json(admin):
    response = admin.post(
        "/api/v1/daily-summaries",
        json={"timezone": "Asia/Tehran", "mode": "titles", "day": "2026-10-31"},
    )
    assert response.status_code == 202


def test_daily_window_custom_and_title(admin, monkeypatch):
    from datetime import datetime
    from zoneinfo import ZoneInfo

    from fastapi import HTTPException

    from lantern.db.schema import now

    tz = "Asia/Tehran"
    local_today = now().astimezone(ZoneInfo(tz)).date()
    past = local_today - timedelta(days=2)
    start, end = daily.window(tz, past)
    assert end - start == timedelta(days=1)
    with pytest.raises(HTTPException):
        daily.window(tz, local_today + timedelta(days=1))
    _, item = ingest(admin)
    past_noon = datetime(past.year, past.month, past.day, 12, tzinfo=ZoneInfo(tz)).astimezone(
        ZoneInfo("UTC")
    )
    with engine().begin() as db:
        db.execute(
            items.update().where(items.c.id == uuid.UUID(item["id"])).values(published_at=past_noon)
        )
    monkeypatch.setattr(daily, "selection", lambda: {"provider": "disabled", "model": "fixture"})
    daily.enqueue(actor(), tz, "titles", past)
    assert run_once("daily_summary")
    result = admin.get("/api/v1/briefings").json()[0]
    assert result["title"].startswith("Intelligence Briefing - ")
    assert str(past) in result["title"]
    assert result["body"]["items"][0]["item_id"] == item["id"]


def test_daily_summary_citations_and_timezone(admin, monkeypatch):
    _, item = ingest(admin)
    monkeypatch.setattr(daily, "selection", lambda: {"provider": "lmstudio", "model": "fixture"})
    monkeypatch.setattr(
        daily,
        "request_json",
        lambda *a, **_k: {
            "points": [{"text": "A synthetic advisory was collected.", "citation_ids": ["1"]}]
        },
    )
    job = daily.enqueue(actor(), "Asia/Tehran")
    assert daily.enqueue(actor(), "Asia/Tehran")["id"] == job["id"]
    assert run_once("daily_summary")
    result = admin.get("/api/v1/briefings").json()[0]
    assert result["body"]["kind"] == "daily_summary"
    assert result["body"]["timezone"] == "Asia/Tehran"
    assert result["body"]["items"][0]["urls"] == ["https://example.org/report-1"]
    assert result["body"]["items"][0]["item_id"] == item["id"]
    export = admin.get(f"/api/v1/briefings/{result['id']}/export").text
    assert "AI generated" in export and "[1]" in export and "https://example.org/report-1" in export
    start, end = daily.window("Asia/Tehran")
    assert start.astimezone(__import__("zoneinfo").ZoneInfo("Asia/Tehran")).hour == 0
    assert end - start < timedelta(days=1)


def test_daily_summary_includes_cves_only_when_ai_on(admin, monkeypatch):
    from datetime import UTC
    from zoneinfo import ZoneInfo

    from sqlalchemy.dialects.postgresql import insert

    from lantern.db.schema import cves, now
    from lantern.services import daily

    _, item = ingest(admin)
    tz = "Asia/Tehran"
    published = now().astimezone(ZoneInfo(tz)).replace(hour=0, minute=0, second=0, microsecond=0)
    with engine().begin() as db:
        db.execute(
            insert(cves).values(
                cve_id="CVE-2026-9001",
                published_at=published.astimezone(UTC),
                modified_at=published.astimezone(UTC),
                summary="Synthetic critical flaw for daily summary coverage.",
                severity="critical",
                cvss_score=9.8,
                cvss_version="3.1",
                nvd_url="https://nvd.nist.gov/vuln/detail/CVE-2026-9001",
                synced_at=now(),
            )
        )
    monkeypatch.setattr(daily, "selection", lambda: {"provider": "disabled", "model": ""})
    daily.enqueue(actor(), tz, "titles")
    assert run_once("daily_summary")
    body = admin.get("/api/v1/briefings").json()[0]["body"]
    assert body["kind"] == "title_digest"
    assert any(m.get("cve_id") == "CVE-2026-9001" for m in body["items"])
    assert "No AI was used" in body["coverage"]
    cve_citations = {m["citation"] for m in body["items"] if m.get("kind") == "cve"}
    catalog = [point for point in body["points"] if point.get("source") == "catalog"]
    assert catalog and cve_citations <= set(catalog[0].get("citation_ids") or [])
    for point in body["points"]:
        if point.get("source") == "catalog":
            continue
        cited = set(point.get("citation_ids") or []) | set(point.get("evidence_ids") or [])
        assert not cited & cve_citations
    first_id = admin.get("/api/v1/briefings").json()[0]["id"]
    assert admin.delete(f"/api/v1/briefings/{first_id}").status_code == 204
    monkeypatch.setattr(daily, "selection", lambda: {"provider": "lmstudio", "model": "fixture"})
    captured: dict = {}

    def fake_request(_messages, _schema, _provider, _model, **_k):
        payload = __import__("json").loads(_messages[1]["content"])
        captured["cves"] = payload.get("cves", [])
        captured["cve_count"] = payload.get("cve_count")
        return {
            "points": [
                {
                    "text": "A critical NVD advisory and collected report were noted.",
                    "citation_ids": ["1", "2"],
                }
            ]
        }

    monkeypatch.setattr(daily, "request_json", fake_request)
    daily.enqueue(actor(), tz)
    assert run_once("daily_summary")
    assert captured["cves"] and captured["cves"][0]["cve_id"] == "CVE-2026-9001"
    assert captured.get("cve_count") == 1
    result = admin.get("/api/v1/briefings").json()[0]["body"]
    assert result["kind"] == "daily_summary"
    assert any(m.get("cve_id") == "CVE-2026-9001" for m in result["items"])


def test_daily_summary_splits_overmerged_unrelated_reports(admin, monkeypatch):
    one, two = two_posts(admin)
    with engine().begin() as db:
        db.execute(
            items.update()
            .where(items.c.id == uuid.UUID(one["id"]))
            .values(title="CVE-2026-7777 in Product A advisory")
        )
        db.execute(
            items.update()
            .where(items.c.id == uuid.UUID(two["id"]))
            .values(title="CVE-2026-8888 in Product B advisory")
        )
    monkeypatch.setattr(daily, "selection", lambda: {"provider": "lmstudio", "model": "fixture"})
    monkeypatch.setattr(
        daily,
        "request_json",
        lambda *a, **_k: {
            "points": [
                {
                    "text": "Both products were impacted in one campaign.",
                    "citation_ids": ["1", "2"],
                }
            ]
        },
    )
    daily.enqueue(actor(), "UTC")
    assert run_once("daily_summary")
    body = admin.get("/api/v1/briefings").json()[0]["body"]
    cited = {cid for point in body["points"] for cid in point["citation_ids"]}
    ev = {cid for point in body["points"] for cid in point.get("evidence_ids") or []}
    assert cited >= {"1", "2"}
    assert ev >= {"ev1", "ev2"}
    assert len(body["points"]) == 2
    assert all(p.get("source") == "title" for p in body["points"])
    assert all("campaign" not in p["text"].lower() for p in body["points"])
    assert "over-merged" in body["coverage"]


def test_daily_summary_title_url_does_not_fail_job(admin, monkeypatch):
    one, two = two_posts(admin)
    with engine().begin() as db:
        db.execute(
            items.update()
            .where(items.c.id == uuid.UUID(two["id"]))
            .values(title="Advisory at https://example.org/second now public")
        )
    monkeypatch.setattr(daily, "selection", lambda: {"provider": "lmstudio", "model": "fixture"})
    monkeypatch.setattr(
        daily,
        "request_json",
        lambda *a, **_k: {
            "points": [{"text": "Only the first report was summarized.", "citation_ids": ["1"]}]
        },
    )
    daily.enqueue(actor(), "UTC")
    assert run_once("daily_summary")
    briefing = admin.get("/api/v1/briefings").json()
    assert briefing
    title_point = next(p for p in briefing[0]["body"]["points"] if p.get("source") == "title")
    assert "https://" not in title_point["text"]


def test_daily_summary_lists_cves_the_model_skipped(admin, monkeypatch):

    from sqlalchemy.dialects.postgresql import insert

    from lantern.db.schema import cves, now

    ingest(admin)
    tz = "UTC"
    published = now() - timedelta(minutes=5)
    with engine().begin() as db:
        for idx, severity in enumerate(("critical", "high"), start=1):
            db.execute(
                insert(cves).values(
                    cve_id=f"CVE-2026-91{idx:02d}",
                    published_at=published,
                    modified_at=published,
                    summary=f"Synthetic flaw {idx}.",
                    severity=severity,
                    cvss_score=8.0,
                    cvss_version="3.1",
                    nvd_url=f"https://nvd.nist.gov/vuln/detail/CVE-2026-91{idx:02d}",
                    synced_at=now(),
                )
            )
    monkeypatch.setattr(daily, "selection", lambda: {"provider": "lmstudio", "model": "fixture"})
    captured: dict = {}

    def fake_request(_messages, _schema, _provider, _model, **_k):
        payload = __import__("json").loads(_messages[1]["content"])
        captured["cve_count"] = payload.get("cve_count")
        return {"points": [{"text": "Only the news report was summarized.", "citation_ids": ["1"]}]}

    monkeypatch.setattr(daily, "request_json", fake_request)
    daily.enqueue(actor(), tz)
    assert run_once("daily_summary")
    assert captured.get("cve_count") == 2
    body = admin.get("/api/v1/briefings").json()[0]["body"]
    cited = {cid for point in body["points"] for cid in point["citation_ids"]}
    assert cited >= {"1", "2", "3"}
    assert "CVE-2026-9101" in " ".join(p["text"] for p in body["points"])
    assert "listed from NVD metadata only" in body["coverage"]


def test_daily_summary_lists_reports_the_model_skipped(admin, monkeypatch):
    one, two = two_posts(admin)
    monkeypatch.setattr(daily, "selection", lambda: {"provider": "lmstudio", "model": "fixture"})
    monkeypatch.setattr(
        daily,
        "request_json",
        lambda *a, **_k: {
            "points": [{"text": "Only the first report was mentioned.", "citation_ids": ["1"]}]
        },
    )
    daily.enqueue(actor(), "UTC")
    assert run_once("daily_summary")
    body = admin.get("/api/v1/briefings").json()[0]["body"]
    cited = {cid for point in body["points"] for cid in point["citation_ids"]}
    assert cited >= {"1", "2"}
    assert len(body["points"]) == 2
    assert "listed from their titles only" in body["coverage"]
    assert {one["id"], two["id"]} <= {item["item_id"] for item in body["items"]}


def test_daily_summary_invalid_citation_never_published(admin, monkeypatch):
    ingest(admin)
    monkeypatch.setattr(daily, "selection", lambda: {"provider": "lmstudio", "model": "fixture"})
    monkeypatch.setattr(
        daily,
        "request_json",
        lambda *a, **_k: {"points": [{"text": "Synthetic", "citation_ids": ["unlisted"]}]},
    )
    job = daily.enqueue(actor(), "UTC")
    assert run_once("daily_summary")
    row = admin.get(f"/api/v1/jobs/{job['id']}").json()
    assert row["status"] == "failed" and row["safe_error_code"] == "invalid_briefing_citation"
    assert admin.get("/api/v1/briefings").json() == []


def test_relationship_correction_owner_isolation_and_stale_decisions(admin, monkeypatch):
    one, two = two_posts(admin)
    monkeypatch.setattr(
        stories,
        "classify",
        lambda *a, **_k: {
            "relationship": "same_event",
            "confidence": 0.96,
            "method": "lmstudio",
            "model_id": "fixture",
        },
    )
    stories.enqueue(actor(), uuid.UUID(one["id"]))
    assert run_once("relationships")
    relation = admin.get("/api/v1/relationships").json()[0]
    assert relation["relationship"] == "same_event"
    assert stories.list_relations(uuid.uuid4()) == []
    with engine().begin() as db:
        db.execute(
            items.update().where(items.c.id == uuid.UUID(one["id"])).values(content_hash="edited")
        )
    assert admin.get("/api/v1/relationships").json() == []
    corrected = admin.post(
        "/api/v1/relationships",
        json={"left_id": one["id"], "right_id": two["id"], "relationship": "different"},
    )
    assert corrected.status_code == 200 and corrected.json()["manual"]
    stories.enqueue(actor(), uuid.UUID(one["id"]))
    run_once("relationships")
    assert admin.get("/api/v1/relationships").json()[0]["relationship"] == "different"


def test_low_confidence_grouping_abstains(admin, monkeypatch):
    one, _ = two_posts(admin)
    monkeypatch.setattr(
        stories,
        "classify",
        lambda *a, **_k: {
            "relationship": "same_event",
            "confidence": 0.6,
            "method": "lmstudio",
            "model_id": "fixture",
        },
    )
    stories.enqueue(actor(), uuid.UUID(one["id"]))
    run_once("relationships")
    assert admin.get("/api/v1/relationships").json()[0]["relationship"] == "uncertain"


def test_laya_contract_and_abstention():
    real = httpx.Client

    def handler(request):
        payload = json.loads(request.content)
        assert request.url.path == "/v1/systemone"
        assert payload["model"] == "multilingual"
        assert set(payload["questions"]["relationship"]["criteria"]) == {
            "same_event",
            "related",
            "different",
            "uncertain",
        }
        return httpx.Response(
            200,
            json={
                "answers": {
                    "relationship": {
                        "choice": "same_event",
                        "answer_confidence": 0.95,
                        "abstention": True,
                    }
                }
            },
        )

    with patch(
        "lantern.ai.relationships.httpx.Client",
        side_effect=lambda **kw: real(transport=httpx.MockTransport(handler), **kw),
    ):
        result = classify(
            {"title": "A", "text": "data"},
            {"title": "B", "text": "data"},
            {"mode": "decision", "decision_model": "multilingual"},
            {"provider": "disabled"},
        )
    assert result["relationship"] == "uncertain" and result["method"] == "laya"


@pytest.mark.parametrize("url", ["https://example.com", "file:///etc/passwd"])
def test_laya_endpoint_is_operator_local_only(monkeypatch, url):
    from lantern.ai.relationships import laya_service

    monkeypatch.setenv("LANTERN_LAYA_URL", url)
    with pytest.raises(ValueError, match="invalid_laya_endpoint"):
        laya_service()


def test_laya_health_reports_service_reachability_only():
    from lantern.ai.relationships import status

    real = httpx.Client

    def handler(request):
        assert request.url.path == "/health"
        return httpx.Response(200, json={"status": "ok", "models": []})

    with patch(
        "lantern.ai.relationships.httpx.Client",
        side_effect=lambda **kw: real(transport=httpx.MockTransport(handler), **kw),
    ):
        assert status() == {"status": "available"}


def test_auto_classification_queues_new_items_only_after_optin(admin):
    _, item = ingest(admin)
    assert not run_once("relationships")
    stories.configure({"mode": "llm", "decision_model": "multilingual", "automatic": True}, actor())
    src = admin.get("/api/v1/sources").json()[0]
    admin.post(f"/api/v1/sources/{src['id']}/refresh")
    run_once(fetcher=lambda *_: Response(200, FEED, {}))
    job = claim("relationships")
    assert str(job["item_id"]) == item["id"] and job["owner_id"] == actor()
