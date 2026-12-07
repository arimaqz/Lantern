import importlib.util
import json
from datetime import timedelta
from pathlib import Path
from unittest.mock import patch

import httpx
import pytest
import sqlalchemy as sa

from lantern.db import engine
from lantern.db.schema import items, now, sources
from lantern.domain.rsshub_errors import (
    classify_rsshub_failure,
    extract_rsshub_error_detail,
    parse_gateway_error_code,
)
from lantern.domain.social import normalize_source, rsshub_route
from lantern.domain.source_errors import social_http_error
from lantern.ingestion.social import fetch_source
from lantern.jobs.worker import run_once, schedule


@pytest.mark.parametrize(
    "kind,value,expected",
    [
        ("telegram", "@onhex_ir", "https://t.me/onhex_ir"),
        ("telegram", "https://t.me/s/OnHex_IR", "https://t.me/onhex_ir"),
        ("x", "@BleepinComputer", "https://x.com/bleepincomputer"),
        ("x", "https://twitter.com/BleepinComputer", "https://x.com/bleepincomputer"),
    ],
)
def test_profile_normalization(kind, value, expected):
    assert normalize_source(kind, value) == expected


@pytest.mark.parametrize(
    "kind,value",
    [
        ("telegram", "https://127.0.0.1/feed"),
        ("telegram", "onhex_ir/../evil"),
        ("telegram", "https://t.me/onhex_ir/123"),
        ("x", "https://x.com/account/status/1"),
        ("x", "user?url=http://localhost"),
        ("x", "a%2fb"),
    ],
)
def test_source_cannot_select_routes_or_internal_urls(kind, value):
    with pytest.raises(ValueError):
        normalize_source(kind, value)


def transport(monkeypatch, tmp_path, handler):
    key = tmp_path / "gateway"
    key.write_text("synthetic-gateway-key")
    monkeypatch.setenv("LANTERN_RSSHUB_KEY_FILE", str(key))
    real = httpx.Client
    return patch(
        "lantern.ingestion.social.httpx.Client",
        side_effect=lambda **kw: real(transport=httpx.MockTransport(handler), **kw),
    )


@pytest.mark.parametrize(
    "kind,handle,original",
    [
        ("telegram", "onhex_ir", "https://t.me/onhex_ir/123"),
        ("x", "BleepinComputer", "https://x.com/BleepinComputer/status/123"),
    ],
)
def test_social_ingestion_preview_replay_and_original_provenance(
    admin, monkeypatch, tmp_path, kind, handle, original
):
    xml = f"<rss><channel><item><guid>123</guid><title>گزارش آزمایشی</title><link>{original}</link><description>Synthetic social report for provenance verification.</description></item></channel></rss>".encode()

    def handler(request):
        assert request.headers["Authorization"] == "Bearer synthetic-gateway-key"
        assert request.url.path == rsshub_route(kind, handle)
        return httpx.Response(
            200, content=xml, headers={"content-type": "application/rss+xml", "etag": "test-v1"}
        )

    data = {"name": "Social fixture", "adapter_type": kind, "url": "@" + handle}
    preview = admin.post("/api/v1/source-previews", json=data)
    assert preview.status_code == 202
    src = admin.post("/api/v1/sources", json=data)
    assert src.status_code == 201
    assert src.json()["url"] == normalize_source(kind, handle)
    with transport(monkeypatch, tmp_path, handler):
        assert run_once("preview")
        assert admin.get("/api/v1/jobs/" + preview.json()["id"]).json()["result"]["count"] == 1
        for _ in range(2):
            assert admin.post("/api/v1/sources/" + src.json()["id"] + "/refresh").status_code == 202
            assert run_once("ingest")
    result = admin.get("/api/v1/items", params={"source_kind": kind}).json()["items"]
    assert len(result) == 1
    assert result[0]["sources"][0]["original_url"] == original
    assert result[0]["sources"][0]["source_type"] == kind
    assert "gateway" not in json.dumps(result)


def test_missing_x_auth_is_action_required_not_empty_feed(admin, monkeypatch, tmp_path):
    src = admin.post(
        "/api/v1/sources",
        json={"name": "X fixture", "adapter_type": "x", "url": "@BleepinComputer"},
    ).json()

    def handler(request):
        return httpx.Response(503, json={"code": "x_auth_required"})

    with transport(monkeypatch, tmp_path, handler):
        job = admin.post("/api/v1/sources/" + src["id"] + "/refresh").json()
        assert run_once("ingest")
    outcome = admin.get("/api/v1/jobs/" + job["id"]).json()
    assert outcome["status"] == "failed" and outcome["attempt_count"] == 1
    assert outcome["safe_error_code"] == "x_auth_required"
    row = next(s for s in admin.get("/api/v1/sources").json() if s["id"] == src["id"])
    assert row["health"] == "auth_required"
    with engine().begin() as db:
        db.execute(sources.update().values(next_due_at=now() - timedelta(hours=1)))
    assert schedule() == 0


def test_invalid_original_url_never_commits_social_feed(admin, monkeypatch, tmp_path):
    src = admin.post(
        "/api/v1/sources", json={"name": "Telegram", "adapter_type": "telegram", "url": "@onhex_ir"}
    ).json()

    def handler(request):
        return httpx.Response(
            200,
            content=b"<rss><channel><item><link>https://example.org/article</link><title>Bad provenance</title></item></channel></rss>",
            headers={"content-type": "application/rss+xml"},
        )

    with transport(monkeypatch, tmp_path, handler):
        job = admin.post("/api/v1/sources/" + src["id"] + "/refresh").json()
        run_once("ingest")
    assert (
        admin.get("/api/v1/jobs/" + job["id"]).json()["safe_error_code"]
        == "social_original_url_required"
    )
    with engine().connect() as db:
        assert db.scalar(sa.select(sa.func.count()).select_from(items)) == 0


def test_rsshub_connection_refused_is_actionable(admin, monkeypatch, tmp_path):
    src = admin.post(
        "/api/v1/sources",
        json={"name": "Telegram", "adapter_type": "telegram", "url": "@onhex_ir"},
    ).json()

    def handler(request):
        raise httpx.ConnectError("Connection refused", request=request)

    with transport(monkeypatch, tmp_path, handler):
        job = admin.post("/api/v1/sources/" + src["id"] + "/verify").json()
        assert run_once("verify")
    outcome = admin.get("/api/v1/jobs/" + job["id"]).json()
    assert outcome["safe_error_code"] == "rsshub_unreachable"
    row = next(s for s in admin.get("/api/v1/sources").json() if s["id"] == src["id"])
    assert row["safe_error_code"] == "rsshub_unreachable"


def test_internal_rsshub_url_cannot_be_selected_by_source(monkeypatch, tmp_path):
    monkeypatch.setenv("LANTERN_RSSHUB_URL", "https://external.example")
    with pytest.raises(ValueError, match="invalid_rsshub_endpoint"):
        fetch_source("telegram", "https://t.me/onhex_ir")


def test_rsshub_error_detail_and_classification():
    html = (
        b'<html>Error Message:<br/><code class="details">Error: Unable to fetch message feed'
        b" from this channel.</code></html>"
    )
    assert "Unable to fetch message feed" in extract_rsshub_error_detail(html)
    assert (
        classify_rsshub_failure("telegram", 503, extract_rsshub_error_detail(html))
        == "telegram_channel_inaccessible"
    )
    assert (
        classify_rsshub_failure("x", 503, "Error: Twitter API returned an incomplete user response")
        == "social_profile_not_found"
    )
    assert parse_gateway_error_code(b'{"code":"telegram_channel_inaccessible"}') == (
        "telegram_channel_inaccessible"
    )
    assert str(social_http_error(502, b'{"code":"social_profile_not_found"}')) == (
        "social_profile_not_found"
    )


def test_restricted_gateway_routes_and_dns_rebinding(monkeypatch):
    spec = importlib.util.spec_from_file_location(
        "social_gateway", Path(__file__).parents[2] / "deploy/docker/social_gateway.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert module.allowed_route(rsshub_route("telegram", "onhex_ir")) == "telegram"
    for path in [
        "/",
        "/telegram/channel/onhex_ir",
        "/telegram/channel/onhex_ir/showLinkPreview=1",
        "/twitter/search/anything",
        "/telegram/channel/../foo",
        "/telegram/channel/onhex_ir/" + "showLinkPreview=0?url=http://127.0.0.1",
    ]:
        assert module.allowed_route(path) is None
    monkeypatch.setattr(
        module.socket,
        "getaddrinfo",
        lambda *a, **kw: [
            (2, 1, 6, "", ("149.154.167.99", 443)),
            (2, 1, 6, "", ("127.0.0.1", 443)),
        ],
    )
    with pytest.raises(ValueError, match="destination_denied"):
        module.public_target("t.me", 443)
    with pytest.raises(ValueError, match="destination_denied"):
        module.public_target("example.org", 443)
