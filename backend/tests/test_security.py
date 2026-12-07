import socket
from unittest.mock import patch

import pytest
from pydantic import ValidationError

from lantern.ai.providers import Summary
from lantern.domain.content import PolicyError, public_url
from lantern.ingestion.fetch import resolve
from lantern.ingestion.rss import parse


@pytest.mark.parametrize(
    "url",
    [
        "file:///etc/passwd",
        "http://localhost/",
        "http://127.0.0.1",
        "http://127.1",
        "http://2130706433",
        "http://0x7f000001",
        "http://10.0.0.1",
        "http://169.254.169.254",
        "http://[::1]",
        "http://[::ffff:127.0.0.1]",
        "http://224.0.0.1",
        "https://example.org:8443/",
        "https://user:secret@example.org/",
        "http://%31%32%37.0.0.1",
        "https://example.org\\@127.0.0.1/",
        "http://postgres/",
        "http://example.internal/",
        "https://example.org\r\nX-Test:1",
    ],
)
def test_reject_unsafe_urls(url):
    with pytest.raises(PolicyError):
        public_url(url)


def test_auth_me_never_returns_password_hash(admin):
    body = admin.get("/api/v1/auth/me").json()
    assert "password_hash" not in body


def test_identity_preserves_meaningful_query():
    assert public_url("https://Example.org/a?id=42#section") == "https://example.org/a?id=42"


@pytest.mark.parametrize(
    "url",
    [
        "http://[64:ff9b::7f00:1]/",
        "http://[fec0::1]/",
        "https://example.org/a><img>",
    ],
)
def test_reject_nat64_site_local_and_markup_urls(url):
    with pytest.raises(PolicyError):
        public_url(url)


def test_all_dns_answers_checked():
    answers = [
        (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("8.8.8.8", 443)),
        (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.0.1", 443)),
    ]
    with patch("socket.getaddrinfo", return_value=answers), pytest.raises(PolicyError):
        resolve("example.org", 443)


def test_parser_entities_denied():
    with pytest.raises(PolicyError, match="invalid_xml"):
        parse(
            b'<!DOCTYPE rss [<!ENTITY secret SYSTEM "file:///etc/passwd">]><rss><channel>&secret;</channel></rss>'
        )


def test_truncates_large_feeds_to_latest_entries():
    items = "".join(
        f"<item><guid>{i}</guid><title>T{i}</title>"
        f"<link>https://example.org/{i}</link><description>x</description></item>"
        for i in range(520)
    )
    body = f"<rss><channel>{items}</channel></rss>".encode()
    result = parse(body)
    assert len(result) == 500
    assert result[0].key == "0"
    assert result[-1].key == "499"


def test_html_is_text_not_executable():
    value = parse(
        b'<rss><channel><item><guid>1</guid><title><![CDATA[<b>Advisory</b>]]></title><link>https://example.org/a</link><description><![CDATA[<script>steal()</script><p>Safe text</p><img src="x" onerror="steal()">]]></description></item></channel></rss>'
    )
    assert value[0].text == "Safe text"
    assert value[0].title == "Advisory"


@pytest.mark.parametrize(
    "body",
    [b"<html/>", b"<rss>", b"<rss><channel><item><title>No link</title></item></channel></rss>"],
)
def test_invalid_feeds_fail(body):
    with pytest.raises(PolicyError):
        parse(body)


def test_atom_and_empty_feed():
    assert parse(b'<feed xmlns="http://www.w3.org/2005/Atom"/>') == []
    entry = parse(
        b'<feed xmlns="http://www.w3.org/2005/Atom"><entry><id>tag:1</id><title>Report</title><link href="https://example.org/1"/><summary>Text</summary><published>2026-10-28T12:00:00Z</published></entry></feed>'
    )[0]
    assert entry.key == "tag:1" and entry.published.tzinfo


@pytest.mark.parametrize(
    "extra",
    [
        {"urls": ["https://fake.org"]},
        {"overview": "See https://fake.org"},
        {"key_points": ["<script>x</script>"]},
    ],
)
def test_ai_cannot_author_links_or_markup(extra):
    with pytest.raises(ValidationError):
        Summary.model_validate(
            {"overview": "Reported advisory", "key_points": [], "uncertainties": [], **extra}
        )


def test_auth_and_csrf(admin):
    admin.headers.pop("x-csrf-token")
    assert (
        admin.post(
            "/api/v1/sources", json={"name": "test", "url": "https://example.org/feed"}
        ).status_code
        == 403
    )
    admin.headers["origin"] = "https://evil.example"
    assert admin.post("/api/v1/auth/logout").status_code == 403


def test_anonymous_is_blocked(client):
    assert client.get("/api/v1/items").status_code == 401
    assert client.get("/api/v1/sources").status_code == 401


def test_errors_do_not_echo_credentials(client):
    result = client.post(
        "/api/v1/auth/login",
        json={"username": "x", "password": "private-marker", "secret": "never-echo"},
    )
    assert result.status_code == 422
    assert "private-marker" not in result.text and "never-echo" not in result.text


def test_logout_revokes_session(admin):
    assert admin.post("/api/v1/auth/logout").status_code == 200
    assert admin.get("/api/v1/auth/me").status_code == 401


def test_security_headers(client, admin):
    response = admin.get("/api/v1/auth/me")
    headers = response.headers
    assert headers["x-content-type-options"] == "nosniff"
    assert headers["x-frame-options"] == "DENY"
    assert headers["referrer-policy"] == "no-referrer"
    assert headers["cross-origin-opener-policy"] == "same-origin"
    assert headers["cross-origin-resource-policy"] == "same-origin"
    assert "accelerometer=()" in headers["permissions-policy"]
    assert "object-src 'none'" in headers["content-security-policy"]
    assert headers.get("strict-transport-security") is None
    health = client.get("/api/v1/health/live")
    assert health.headers["x-content-type-options"] == "nosniff"


def test_unhandled_errors_stay_opaque(admin, monkeypatch):
    from fastapi.testclient import TestClient

    from lantern.api.main import app
    from lantern.config import settings
    from lantern.services import reader

    def broken():
        raise RuntimeError("synthetic-internal-detail-never-echo")

    monkeypatch.setattr(reader, "source_list", broken)
    with TestClient(app, base_url=settings().origin, raise_server_exceptions=False) as client:
        client.cookies.update(admin.cookies)
        client.headers.update(admin.headers)
        response = client.get("/api/v1/sources")
    assert response.status_code == 500
    body = response.json()
    assert body["code"] == "unexpected_error"
    assert "synthetic-internal-detail-never-echo" not in response.text


def test_policy_errors_use_safe_codes_only():
    from lantern.security.errors import policy_code

    assert policy_code(PolicyError("unsafe_url")) == "unsafe_url"
    assert policy_code(PolicyError("upstream_403")) == "upstream_403"
    assert policy_code(PolicyError("file:///etc/passwd leaked")) == "unsafe_input"


def test_jobs_hide_other_accounts(admin, monkeypatch):
    import json
    from unittest.mock import patch
    from uuid import UUID

    import httpx
    from test_reader import ingest

    from lantern.config import settings
    from lantern.jobs.worker import run_once
    from lantern.services.reader import enqueue

    monkeypatch.setenv("LANTERN_AI_PROVIDER", "ollama")
    monkeypatch.setenv("LANTERN_AI_MODEL", "synthetic-test-model")
    settings.cache_clear()
    try:
        created = admin.post(
            "/api/v1/users",
            json={
                "username": "jobowner",
                "password": "synthetic-test-password-only",
                "role": "reader",
                "display_name": "Owner",
            },
        )
        assert created.status_code == 201, created.text
        owner = UUID(created.json()["id"])
        admin.post(
            "/api/v1/users",
            json={
                "username": "jobpeeker",
                "password": "synthetic-test-password-only",
                "role": "reader",
            },
        )
        _, item = ingest(admin)
        login = admin.post(
            "/api/v1/auth/login",
            json={"username": "jobowner", "password": "synthetic-test-password-only"},
        )
        admin.headers["x-csrf-token"] = login.json()["csrf_token"]
        body = {"overview": "Synthetic.", "key_points": ["One fact."], "uncertainties": []}

        def handler(request):
            return httpx.Response(200, json={"message": {"content": json.dumps(body)}})

        real = httpx.Client
        with patch(
            "lantern.ai.providers.httpx.Client",
            side_effect=lambda **kw: real(transport=httpx.MockTransport(handler), **kw),
        ):
            queued = enqueue("summary", owner, item_id=UUID(item["id"]))
            assert queued["status"] == "queued"
            assert run_once("summary")
        job_id = queued["id"]
        login = admin.post(
            "/api/v1/auth/login",
            json={"username": "jobpeeker", "password": "synthetic-test-password-only"},
        )
        admin.headers["x-csrf-token"] = login.json()["csrf_token"]
        assert admin.get(f"/api/v1/jobs/{job_id}").status_code == 404
    finally:
        settings.cache_clear()


def test_login_throttling(client):
    from lantern.config import settings

    client.headers["origin"] = settings().origin
    for _ in range(10):
        assert (
            client.post(
                "/api/v1/auth/login", json={"username": "missing", "password": "synthetic"}
            ).status_code
            == 401
        )
    assert (
        client.post(
            "/api/v1/auth/login", json={"username": "missing", "password": "synthetic"}
        ).status_code
        == 429
    )
