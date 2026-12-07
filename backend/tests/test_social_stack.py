import json

import httpx
import pytest
import sqlalchemy as sa

from lantern.db import engine
from lantern.db.schema import jobs, users
from lantern.jobs import social_stack as manager
from lantern.services import social_stack as service
from lantern.services.maintenance_fence import begin, end


@pytest.fixture(autouse=True)
def isolated_social(monkeypatch, tmp_path):
    monkeypatch.setenv("LANTERN_SOCIAL_DIR", str(tmp_path / "social"))
    monkeypatch.delenv("LANTERN_RSSHUB_URL", raising=False)
    monkeypatch.delenv("LANTERN_RSSHUB_KEY_FILE", raising=False)


def test_anonymous_and_reader_cannot_control_the_stack(admin):
    import os

    from fastapi.testclient import TestClient

    from lantern.api.main import app

    with TestClient(
        app, base_url=os.environ.get("LANTERN_ORIGIN", "http://127.0.0.1:8080")
    ) as anon:
        assert anon.get("/api/v1/social-stack").status_code == 401
    with engine().begin() as db:
        db.execute(users.update().values(role="reader"))
    assert admin.get("/api/v1/social-stack").status_code == 403
    assert admin.post("/api/v1/social-stack/start").status_code == 403
    assert admin.post("/api/v1/social-stack/stop").status_code == 403


def test_start_is_queued_until_the_local_manager_runs(admin):
    called = []
    response = admin.post("/api/v1/social-stack/start")
    assert response.status_code == 202
    assert called == []
    body = response.json()
    assert "gateway_key" not in response.text
    assert manager.run_once(
        start=lambda: called.append("start"), stop=lambda: called.append("stop")
    )
    assert called == ["start"]
    with engine().connect() as db:
        job = db.execute(sa.select(jobs.c.status).where(jobs.c.id == body["job_id"])).scalar()
    assert job == "succeeded"
    assert service.status()["operation"] is None


def test_failed_starts_do_not_block_another_attempt(admin):
    def unavailable():
        raise OSError("social_service_unavailable")

    for _ in range(5):
        assert admin.post("/api/v1/social-stack/start").status_code == 202
        assert manager.run_once(start=unavailable, stop=lambda: None)
    assert admin.post("/api/v1/social-stack/start").status_code == 202


def test_start_and_stop_commands_are_fixed(monkeypatch):
    from lantern.security import x_credentials as vault

    seen = []

    def fake_run(args, **kwargs):
        seen.append((args, kwargs["env"]))

        class Result:
            returncode = 0

        return Result()

    monkeypatch.setenv("TWITTER_AUTH_TOKEN", "synthetic-token")
    monkeypatch.setattr(manager.subprocess, "run", fake_run)
    monkeypatch.setattr(
        manager.shutil,
        "which",
        lambda name: "powershell.exe" if name == "powershell" else "docker.exe",
    )
    manager.start_stack()
    manager.stop_stack()
    start_args, start_env = seen[0]
    stop_args, stop_env = seen[1]
    assert start_args == [
        "powershell.exe",
        "-NoProfile",
        "-NonInteractive",
        "-File",
        str(vault.ROOT / "scripts" / "Start-Social.ps1"),
    ]
    assert stop_args[-1] == "stop"
    assert "compose.social.yaml" in stop_args[-2]
    assert "TWITTER_AUTH_TOKEN" not in start_env
    assert "TWITTER_AUTH_TOKEN" not in stop_env
    assert "synthetic-token" not in str(start_args) + str(stop_args)


def test_stop_uses_the_fixed_stop_action(admin):
    admin.post("/api/v1/social-stack/stop")
    seen = []
    assert manager.run_once(start=lambda: seen.append("start"), stop=lambda: seen.append("stop"))
    assert seen == ["stop"]


def test_maintenance_refuses_stack_changes(admin):
    with engine().begin() as db:
        begin(db, "restore")
    try:
        response = admin.post("/api/v1/social-stack/start")
        assert response.status_code == 503
        with engine().connect() as db:
            queued = db.scalar(
                sa.select(sa.func.count()).select_from(jobs).where(jobs.c.kind == "social_stack")
            )
        assert queued == 0
    finally:
        with engine().begin() as db:
            end(db)


def test_health_probe_stays_on_the_loopback_gateway(monkeypatch, tmp_path):
    social = tmp_path / "social"
    social.mkdir()
    (social / "gateway_key").write_text("synthetic-gateway-key", encoding="utf-8")
    (social / "rsshub_url").write_text("http://127.0.0.1:8120", encoding="utf-8")
    monkeypatch.setenv("LANTERN_SOCIAL_DIR", str(social))

    def fake_get(url, headers, timeout, follow_redirects, trust_env):
        assert url == "http://127.0.0.1:8120/health"
        assert headers["Authorization"] == "Bearer synthetic-gateway-key"
        assert follow_redirects is False and trust_env is False
        return httpx.Response(200, content=json.dumps({"code": "ready"}).encode())

    monkeypatch.setattr(httpx, "get", fake_get)
    assert service.probe_health() == "healthy"
    assert service.gateway_target() == "http://127.0.0.1:8120"


def test_health_probe_does_not_call_a_public_url(monkeypatch):
    monkeypatch.setenv("LANTERN_RSSHUB_URL", "https://example.com")
    monkeypatch.setenv("LANTERN_RSSHUB_KEY_FILE", "unused")
    called = []
    monkeypatch.setattr(httpx, "get", lambda *args, **kwargs: called.append(args))
    assert service.probe_health() == "invalid_endpoint"
    assert called == []


def test_missing_gateway_is_setup_required(monkeypatch, tmp_path):
    monkeypatch.delenv("LANTERN_RSSHUB_KEY_FILE", raising=False)
    monkeypatch.setenv("LANTERN_SOCIAL_DIR", str(tmp_path))
    assert service.probe_health() == "setup_required"


def test_status_does_not_include_the_gateway_key(admin, monkeypatch, tmp_path):
    social = tmp_path / "social"
    social.mkdir()
    (social / "gateway_key").write_text("synthetic-gateway-key", encoding="utf-8")
    monkeypatch.setenv("LANTERN_SOCIAL_DIR", str(social))
    monkeypatch.setattr(service, "probe_health", lambda: "unreachable")
    text = admin.get("/api/v1/social-stack").text
    assert "synthetic-gateway-key" not in text
