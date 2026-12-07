"""Local-only vs password sessions and mode transitions."""

import sqlalchemy as sa

from lantern.cli import set_password
from lantern.config import settings
from lantern.db import engine
from lantern.db.schema import sessions
from lantern.security.auth import AUTH_LOCAL_ONLY, AUTH_PASSWORD


def _local_session(client, monkeypatch):
    monkeypatch.setenv("LANTERN_LOCAL_ONLY", "1")
    settings.cache_clear()
    client.headers["origin"] = settings().origin
    opened = client.post("/api/v1/auth/local")
    assert opened.status_code == 200, opened.text
    token = opened.cookies.get("lantern_session")
    csrf = opened.json()["csrf_token"]
    client.headers["x-csrf-token"] = csrf
    return token, csrf, opened.json()["user"]


def test_local_only_session_works_while_mode_enabled(client, monkeypatch):
    _token, _csrf, user = _local_session(client, monkeypatch)
    me = client.get("/api/v1/auth/me")
    assert me.status_code == 200
    assert me.json()["id"] == user["id"]
    with engine().connect() as db:
        method = db.scalar(
            sa.select(sessions.c.auth_method).where(sessions.c.user_id == user["id"])
        )
    assert method == AUTH_LOCAL_ONLY


def test_local_session_rejected_after_password_mode_resumes(client, monkeypatch):
    token, csrf, user = _local_session(client, monkeypatch)
    assert client.get("/api/v1/auth/me").status_code == 200
    monkeypatch.delenv("LANTERN_LOCAL_ONLY", raising=False)
    settings.cache_clear()
    try:
        client.headers["origin"] = settings().origin
        client.headers["x-csrf-token"] = csrf
        assert client.get("/api/v1/auth/me").status_code == 401
        password = "synthetic-test-password-only"
        set_password(user["username"], password)
        login = client.post(
            "/api/v1/auth/login",
            json={"username": user["username"], "password": password},
        )
        assert login.status_code == 200, login.text
        client.headers["x-csrf-token"] = login.json()["csrf_token"]
        assert client.get("/api/v1/auth/me").status_code == 200
        with engine().connect() as db:
            method = db.scalar(
                sa.select(sessions.c.auth_method).where(sessions.c.user_id == user["id"])
            )
        assert method == AUTH_PASSWORD
    finally:
        monkeypatch.undo()
        settings.cache_clear()


def test_passwordless_owner_can_receive_password_via_cli(client, monkeypatch):
    _local_session(client, monkeypatch)
    password = "synthetic-test-password-only"
    name = set_password("local", password)
    assert name == "local"
    monkeypatch.delenv("LANTERN_LOCAL_ONLY", raising=False)
    settings.cache_clear()
    try:
        client.headers["origin"] = settings().origin
        login = client.post("/api/v1/auth/login", json={"username": "local", "password": password})
        assert login.status_code == 200
    finally:
        monkeypatch.undo()
        settings.cache_clear()


def test_set_password_clears_existing_sessions(admin):
    me = admin.get("/api/v1/auth/me").json()
    password = "synthetic-replacement-password"
    set_password(me["username"], password)
    assert admin.get("/api/v1/auth/me").status_code == 401
