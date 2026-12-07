import pytest

from lantern.config import settings
from lantern.db import engine
from lantern.db.schema import users
from lantern.security.auth import hasher


@pytest.fixture(autouse=True)
def fresh_settings():
    settings.cache_clear()
    yield
    settings.cache_clear()


def test_local_door_stays_closed(client, monkeypatch):
    monkeypatch.delenv("LANTERN_LOCAL_ONLY", raising=False)
    settings.cache_clear()
    assert settings().local_only is False
    client.headers["origin"] = settings().origin
    assert client.post("/api/v1/auth/local").status_code == 404
    assert client.get("/api/v1/auth/me").status_code == 401


def test_local_only_opens_without_a_password(client, monkeypatch):
    monkeypatch.setenv("LANTERN_LOCAL_ONLY", "1")
    settings.cache_clear()
    try:
        client.headers["origin"] = settings().origin
        denied = client.post(
            "/api/v1/auth/login",
            json={"username": "admin", "password": "synthetic-test-password-only"},
        )
        assert denied.status_code == 403
        assert denied.json()["code"] == "local_only"
        opened = client.post("/api/v1/auth/local")
        assert opened.status_code == 200, opened.text
        user = opened.json()["user"]
        assert user["username"] == "local"
        assert user["role"] == "admin"
        assert user["local_only"] is True
        assert user["profile"]["display_name"] == "Local"
        client.headers["x-csrf-token"] = opened.json()["csrf_token"]
        again = client.post("/api/v1/auth/local")
        assert again.json()["user"]["id"] == user["id"]
        client.headers["x-csrf-token"] = again.json()["csrf_token"]
        me = client.get("/api/v1/auth/me")
        assert me.status_code == 200
        assert me.json()["local_only"] is True
        assert client.get("/api/v1/users").status_code == 404
        saved = client.patch("/api/v1/auth/profile", json={"display_name": "Desk"})
        assert saved.status_code == 200
        assert saved.json()["profile"]["display_name"] == "Desk"
        assert saved.json()["local_only"] is True
    finally:
        monkeypatch.undo()
        settings.cache_clear()


def test_local_only_keeps_the_single_administrator(client, monkeypatch):
    monkeypatch.delenv("LANTERN_LOCAL_ONLY", raising=False)
    settings.cache_clear()
    password = "synthetic-test-password-only"
    with engine().begin() as db:
        db.execute(
            users.insert().values(
                username="testadmin", password_hash=hasher.hash(password), role="admin"
            )
        )
        db.execute(
            users.insert().values(
                username="reader", password_hash=hasher.hash(password), role="reader"
            )
        )
    client.headers["origin"] = settings().origin
    signed = client.post("/api/v1/auth/login", json={"username": "testadmin", "password": password})
    assert signed.status_code == 200
    client.headers["x-csrf-token"] = signed.json()["csrf_token"]
    monkeypatch.setenv("LANTERN_LOCAL_ONLY", "1")
    settings.cache_clear()
    try:
        me = client.get("/api/v1/auth/me")
        assert me.status_code == 200
        assert me.json()["username"] == "testadmin"
        assert me.json()["local_only"] is True
        opened = client.post("/api/v1/auth/local")
        assert opened.json()["user"]["username"] == "testadmin"
        reader = client.post(
            "/api/v1/auth/login",
            json={"username": "reader", "password": password},
        )
        assert reader.status_code == 403
        assert client.get("/api/v1/users").status_code == 404
    finally:
        monkeypatch.undo()
        settings.cache_clear()


def test_local_only_refuses_several_administrators(client, monkeypatch):
    password = "synthetic-test-password-only"
    with engine().begin() as db:
        db.execute(
            users.insert().values(username="one", password_hash=hasher.hash(password), role="admin")
        )
        db.execute(
            users.insert().values(username="two", password_hash=hasher.hash(password), role="admin")
        )
    monkeypatch.setenv("LANTERN_LOCAL_ONLY", "1")
    settings.cache_clear()
    try:
        client.headers["origin"] = settings().origin
        opened = client.post("/api/v1/auth/local")
        assert opened.status_code == 409
        assert opened.json()["code"] == "multiple_accounts"
    finally:
        monkeypatch.undo()
        settings.cache_clear()


def test_local_only_refuses_a_remote_origin(monkeypatch):
    monkeypatch.setenv("LANTERN_LOCAL_ONLY", "1")
    monkeypatch.setenv("LANTERN_ORIGIN", "https://example.com")
    settings.cache_clear()
    try:
        with pytest.raises(ValueError, match="loopback"):
            settings()
    finally:
        monkeypatch.undo()
        settings.cache_clear()


def test_local_username_is_reserved(admin):
    created = admin.post(
        "/api/v1/users",
        json={
            "username": "local",
            "password": "synthetic-test-password-only",
            "role": "reader",
        },
    )
    assert created.status_code == 422
    assert created.json()["code"] == "reserved_username"
