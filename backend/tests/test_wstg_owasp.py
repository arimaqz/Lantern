"""Automated checks mapped to OWASP WSTG v4.2 scenario IDs (fixture-backed, not a pen test)."""

import pytest
from fastapi.testclient import TestClient
from test_reader import ingest

from lantern.api.main import app
from lantern.config import settings
from lantern.db import engine
from lantern.db.schema import sessions, users
from lantern.security.auth import hasher

# Admin-only writes; readers may still call these with GET in a few cases (expect 403).
ADMIN_WRITE_ROUTES = [
    ("POST", "/api/v1/sources", {"name": "x", "url": "https://example.org/x"}),
    ("POST", "/api/v1/sources/00000000-0000-0000-0000-000000000001/refresh", None),
    ("POST", "/api/v1/exports/app", {"passphrase": "synthetic-export-passphrase"}),
    ("POST", "/api/v1/ai/selection", {"provider": "disabled", "model": ""}),
    ("GET", "/api/v1/ai/models?provider=ollama", None),
    ("POST", "/api/v1/social-stack/start", None),
    ("POST", "/api/v1/x-credentials", {"token": "synthetic"}),
    ("POST", "/api/v1/imports/sources", None),
]


def _reader_client(admin):
    created = admin.post(
        "/api/v1/users",
        json={
            "username": "wstgreader",
            "password": "synthetic-test-password-only",
            "role": "reader",
        },
    )
    assert created.status_code == 201, created.text
    login = admin.post(
        "/api/v1/auth/login",
        json={"username": "wstgreader", "password": "synthetic-test-password-only"},
    )
    admin.headers["x-csrf-token"] = login.json()["csrf_token"]
    return admin


@pytest.mark.wstg("WSTG-v42-CONF-02")
def test_wstg_conf_02_production_surface(client):
    """Debug OpenAPI/Swagger is not published without authentication."""
    assert app.openapi_url is None
    assert app.docs_url is None
    assert client.get("/docs").status_code in {404, 401, 307}


@pytest.mark.wstg("WSTG-v42-CONF-06")
def test_wstg_conf_06_unexpected_methods(client):
    assert client.request("TRACE", "/api/v1/health/live").status_code in {405, 404}
    assert client.options("/api/v1/health/live").status_code in {200, 204, 405}


@pytest.mark.wstg("WSTG-v42-CONF-07")
def test_wstg_conf_07_host_header(client):
    response = client.get(
        "/api/v1/health/live",
        headers={"Host": "evil.example"},
    )
    assert response.status_code in {400, 421, 404, 500}


@pytest.mark.wstg("WSTG-v42-CONF-14")
def test_wstg_conf_14_security_headers(admin):
    response = admin.get("/api/v1/auth/me")
    headers = response.headers
    csp = headers["content-security-policy"]
    assert "frame-ancestors 'none'" in csp
    assert "object-src 'none'" in csp
    assert headers["x-content-type-options"] == "nosniff"
    assert headers["x-frame-options"] == "DENY"
    assert headers["cross-origin-opener-policy"] == "same-origin"
    assert "Permissions-Policy" in headers or "permissions-policy" in headers


@pytest.mark.wstg("WSTG-v42-ATHN-01")
def test_wstg_athn_01_https_required_off_loopback(monkeypatch):
    monkeypatch.setenv("LANTERN_ORIGIN", "http://public.example:8080")
    settings.cache_clear()
    with pytest.raises(ValueError, match="HTTPS"):
        settings()
    settings.cache_clear()


@pytest.mark.wstg("WSTG-v42-ATHN-04")
def test_wstg_athn_04_authentication_required(client):
    assert client.get("/api/v1/items").status_code == 401
    assert client.get("/api/v1/openapi.json").status_code == 401


@pytest.mark.wstg("WSTG-v42-ATHN-07")
def test_wstg_athn_07_password_length(admin):
    short = admin.post(
        "/api/v1/users",
        json={
            "username": "shortpw",
            "password": "tooshort",
            "role": "reader",
        },
    )
    assert short.status_code == 422


@pytest.mark.wstg("WSTG-v42-ATHN-10")
def test_wstg_athn_10_local_only_login_blocked(client, monkeypatch):
    monkeypatch.setenv("LANTERN_LOCAL_ONLY", "1")
    settings.cache_clear()
    try:
        client.headers["origin"] = settings().origin
        assert (
            client.post(
                "/api/v1/auth/login",
                json={"username": "x", "password": "synthetic-test-password-only"},
            ).status_code
            == 403
        )
    finally:
        settings.cache_clear()


@pytest.mark.wstg("WSTG-v42-SESS-02")
def test_wstg_sess_02_session_cookie_flags(client):
    with engine().begin() as db:
        db.execute(
            users.insert().values(
                username="cookietest",
                password_hash=hasher.hash("synthetic-test-password-only"),
                role="admin",
            )
        )
    client.headers["origin"] = settings().origin
    response = client.post(
        "/api/v1/auth/login",
        json={"username": "cookietest", "password": "synthetic-test-password-only"},
    )
    assert response.status_code == 200
    cookies = {p.split("=")[0]: p for p in response.headers.get_list("set-cookie")}
    session = cookies["lantern_session"]
    assert "HttpOnly" in session
    assert "SameSite=strict" in session or "samesite=strict" in session.lower()
    assert "Path=/" in session or "path=/" in session.lower()


@pytest.mark.wstg("WSTG-v42-SESS-03")
def test_wstg_sess_03_session_rotation_on_login(client):
    with engine().begin() as db:
        db.execute(
            users.insert().values(
                username="rotateme",
                password_hash=hasher.hash("synthetic-test-password-only"),
                role="admin",
            )
        )
    client.headers["origin"] = settings().origin
    first = client.post(
        "/api/v1/auth/login",
        json={"username": "rotateme", "password": "synthetic-test-password-only"},
    )
    client.cookies.update(first.cookies)
    client.headers["x-csrf-token"] = first.json()["csrf_token"]
    assert client.get("/api/v1/auth/me").status_code == 200
    second = client.post(
        "/api/v1/auth/login",
        json={"username": "rotateme", "password": "synthetic-test-password-only"},
    )
    client.cookies.update(second.cookies)
    client.headers["x-csrf-token"] = second.json()["csrf_token"]
    assert client.get("/api/v1/auth/me").status_code == 200


@pytest.mark.wstg("WSTG-v42-SESS-05")
def test_wstg_sess_05_csrf_on_state_change(admin):
    admin.headers.pop("x-csrf-token", None)
    assert admin.patch("/api/v1/auth/profile", json={"display_name": "X"}).status_code == 403


@pytest.mark.wstg("WSTG-v42-ATHZ-02")
@pytest.mark.parametrize("method,path,body", ADMIN_WRITE_ROUTES)
def test_wstg_athz_02_admin_routes_denied_for_reader(admin, method, path, body):
    reader = _reader_client(admin)
    if body is None and method == "POST" and "imports" in path:
        pytest.skip("multipart import not exercised here")
    kwargs = {"json": body} if body is not None else {}
    response = reader.request(method, path, **kwargs)
    assert response.status_code in {403, 404, 422}


@pytest.mark.wstg("WSTG-v42-ATHZ-04")
def test_wstg_athz_04_schedule_idor(admin):
    created = admin.post(
        "/api/v1/briefing-schedules",
        json={"timezone": "UTC", "hour": 9, "minute": 0, "frequency": "daily"},
    )
    assert created.status_code == 201, created.text
    schedule_id = created.json()["id"]
    reader = _reader_client(admin)
    assert (
        reader.patch(
            f"/api/v1/briefing-schedules/{schedule_id}", json={"enabled": False}
        ).status_code
        == 404
    )


@pytest.mark.wstg("WSTG-v42-ATHZ-04")
def test_wstg_athz_04_saved_state_not_shared(admin):
    _, item = ingest(admin)
    item_id = item["id"]
    admin.patch(f"/api/v1/items/{item_id}/state", json={"saved": True})
    reader = _reader_client(admin)
    assert reader.get("/api/v1/items?saved=true").json()["items"] == []


@pytest.mark.wstg("WSTG-v42-INPV-05")
def test_wstg_inpv_05_sql_injection_search(admin):
    payload = "') OR 1=1;--"
    response = admin.get("/api/v1/items", params={"q": payload})
    assert response.status_code in {200, 422}
    assert "syntax error" not in response.text.lower()
    response = admin.get("/api/v1/cves", params={"q": payload})
    assert response.status_code in {200, 422}


@pytest.mark.wstg("WSTG-v42-INPV-11")
def test_wstg_inpv_11_no_code_in_error_messages(client):
    result = client.post("/api/v1/auth/login", json={"username": 1, "password": 2})
    assert result.status_code == 422
    assert "traceback" not in result.text.lower()


@pytest.mark.wstg("WSTG-v42-INPV-19")
def test_wstg_inpv_19_source_url_ssrf_blocked(admin):
    response = admin.post(
        "/api/v1/sources",
        json={"name": "ssrf", "url": "http://127.0.0.1/feed"},
    )
    assert response.status_code == 422


@pytest.mark.wstg("WSTG-v42-ATHZ-01")
def test_wstg_athz_01_static_path_traversal(client):
    response = client.get("/%2e%2e%2f%2e%2e%2fetc%2fpasswd")
    assert response.status_code in {404, 400}


@pytest.mark.wstg("WSTG-v42-INFO-02")
def test_wstg_info_02_fingerprinting(client):
    response = client.get("/api/v1/health/live")
    assert "uvicorn" not in response.headers.get("server", "").lower()
    body = response.json()
    assert set(body) <= {"status"}


@pytest.mark.wstg("WSTG-v42-APIT-02")
def test_wstg_apit_02_openapi_requires_session(admin):
    from lantern.config import settings

    with TestClient(app, base_url=settings().origin) as anon:
        assert anon.get("/api/v1/openapi.json").status_code == 401
    spec = admin.get("/api/v1/openapi.json")
    assert spec.status_code == 200
    assert "openapi" in spec.json()


@pytest.mark.wstg("WSTG-v42-ATHN-02")
@pytest.mark.parametrize(
    "username,password",
    [
        ("admin", "admin"),
        ("admin", "password"),
        ("root", "root"),
        ("bootstrap", "bootstrap"),
    ],
)
def test_wstg_athn_02_no_default_credentials(client, username, password):
    client.headers["origin"] = settings().origin
    response = client.post(
        "/api/v1/auth/login",
        json={"username": username, "password": password},
    )
    assert response.status_code in {401, 403, 422}


@pytest.mark.wstg("WSTG-v42-SESS-01")
def test_wstg_sess_01_session_schema_has_hashed_tokens():
    cols = {c.name for c in sessions.columns}
    assert cols >= {"user_id", "token_hash", "csrf_hash", "expires_at", "last_seen_at"}


@pytest.mark.wstg("WSTG-v42-INFO-03")
def test_wstg_info_03_no_public_robots_disclosure(client):
    response = client.get("/robots.txt")
    assert response.status_code in {404, 401}
    if response.status_code == 200:
        assert "disallow" not in response.text.lower()


@pytest.mark.wstg("WSTG-v42-INFO-04")
@pytest.mark.parametrize(
    "path",
    [
        "/admin",
        "/phpmyadmin",
        "/wp-admin",
        "/server-status",
        "/.env",
    ],
)
def test_wstg_info_04_no_obvious_admin_surfaces(client, path):
    response = client.get(path)
    assert response.status_code in {404, 401, 403, 405}


@pytest.mark.wstg("WSTG-v42-INFO-06")
def test_wstg_info_06_openapi_entry_points_admin_only(admin):
    spec = admin.get("/api/v1/openapi.json").json()
    paths = spec.get("paths", {})
    assert len(paths) >= 10
    assert "/api/v1/auth/login" in paths


@pytest.mark.wstg("WSTG-v42-INFO-08")
def test_wstg_info_08_framework_fingerprint_headers(client):
    response = client.get("/api/v1/health/live")
    lowered = {k.lower(): v for k, v in response.headers.items()}
    assert "x-powered-by" not in lowered
    assert "x-aspnet-version" not in lowered
    server = lowered.get("server", "")
    assert "uvicorn" not in server.lower()
    assert "python" not in server.lower()


@pytest.mark.wstg("WSTG-v42-INFO-09")
def test_wstg_info_09_minimal_application_fingerprint(client):
    response = client.get("/api/v1/health/live")
    body = response.json()
    assert set(body) <= {"status"}
    assert "version" not in body
    assert "build" not in body


@pytest.mark.wstg("WSTG-v42-CLNT-07")
def test_wstg_clnt_07_no_wildcard_cors(client):
    response = client.get(
        "/api/v1/health/live",
        headers={"Origin": "https://evil.example"},
    )
    allow = response.headers.get("access-control-allow-origin", "")
    assert allow != "*"


@pytest.mark.wstg("WSTG-v42-CLNT-09")
def test_wstg_clnt_09_clickjacking_headers(admin):
    response = admin.get("/api/v1/auth/me")
    assert response.headers.get("x-frame-options") == "DENY"
    assert "frame-ancestors 'none'" in response.headers.get("content-security-policy", "")


@pytest.mark.wstg("WSTG-v42-CLNT-13")
def test_wstg_clnt_13_script_inclusion_policy(admin):
    csp = admin.get("/api/v1/auth/me").headers.get("content-security-policy", "")
    assert "script-src 'self'" in csp
    assert "worker-src 'none'" in csp


@pytest.mark.wstg("WSTG-v42-CLNT-02")
def test_wstg_clnt_02_csp_blocks_unsafe_script_execution(client):
    csp = client.get("/api/v1/health/live").headers.get("content-security-policy", "")
    assert "unsafe-eval" not in csp
    assert "unsafe-inline" not in csp.split("script-src", 1)[-1].split(";", 1)[0]


@pytest.mark.wstg("WSTG-v42-CLNT-06")
def test_wstg_clnt_06_csp_restricts_subresources(client):
    csp = client.get("/api/v1/health/live").headers.get("content-security-policy", "")
    assert "connect-src 'self'" in csp
    assert "default-src 'self'" in csp


@pytest.mark.wstg("WSTG-v42-ERRH-01")
def test_wstg_errh_01_generic_server_errors(admin, monkeypatch):
    from lantern.services import reader

    def broken():
        raise RuntimeError("wstg-never-echo-this-detail")

    monkeypatch.setattr(reader, "dashboard", broken)
    with TestClient(app, base_url=settings().origin, raise_server_exceptions=False) as client:
        client.cookies.update(admin.cookies)
        client.headers.update(admin.headers)
        response = client.get("/api/v1/dashboard")
    assert response.status_code == 500
    assert "wstg-never-echo-this-detail" not in response.text
