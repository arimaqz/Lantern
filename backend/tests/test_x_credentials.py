import json
from unittest.mock import patch

import pytest
import sqlalchemy as sa
from test_lantern import actor

from lantern.db import engine
from lantern.db.schema import app_settings, audit, jobs, users
from lantern.jobs import x_credentials as manager
from lantern.jobs.worker import claim
from lantern.security import x_credentials as vault
from lantern.services import x_credentials as service

TOKEN = "synthetic_x_token_" + "a" * 30
REPLACEMENT = "synthetic_x_token_" + "b" * 30


@pytest.fixture(autouse=True)
def isolated_credentials(monkeypatch, tmp_path):
    monkeypatch.setenv("LANTERN_SOCIAL_DIR", str(tmp_path / "social"))


def test_write_only_api_encryption_rotation_remove(admin, capsys, caplog):
    response = admin.post("/api/v1/x-credentials", json={"token": TOKEN})
    assert response.status_code == 202
    first = response.json()
    assert TOKEN not in response.text
    status = admin.get("/api/v1/x-credentials")
    assert status.json()["configured"] and status.json()["state"] == "queued"
    assert TOKEN not in status.text
    assert vault.load(first["revision"]) == TOKEN
    assert all(TOKEN.encode() not in p.read_bytes() for p in vault.vault().glob("*"))
    assert manager.run_once(reload=lambda: None)
    assert service.status()["state"] == "ready"
    assert (vault.social_directory() / "twitter_auth_token").read_text() == TOKEN
    second = admin.post("/api/v1/x-credentials", json={"token": REPLACEMENT}).json()
    old_key = (vault.vault() / (first["revision"] + ".key")).read_bytes()
    new_key = (vault.vault() / (second["revision"] + ".key")).read_bytes()
    assert old_key != new_key
    assert manager.run_once(reload=lambda: None)
    assert not (vault.vault() / (first["revision"] + ".key")).exists()
    removed = admin.post("/api/v1/x-credentials/remove")
    assert removed.status_code == 202
    assert manager.run_once(reload=lambda: None)
    assert service.status()["state"] == "removed" and not service.status()["configured"]
    assert (vault.social_directory() / "twitter_auth_token").read_text() == ""
    assert list(vault.vault().glob("*")) == []
    with engine().connect() as db:
        metadata = (
            [dict(r) for r in db.execute(sa.select(jobs)).mappings()]
            + [dict(r) for r in db.execute(sa.select(audit)).mappings()]
            + [dict(r) for r in db.execute(sa.select(app_settings)).mappings()]
        )
    assert TOKEN not in json.dumps(metadata, default=str)
    assert REPLACEMENT not in json.dumps(metadata, default=str)
    output = capsys.readouterr()
    assert TOKEN not in output.out + output.err + caplog.text


@pytest.mark.parametrize(
    "token",
    [
        TOKEN + "\n",
        "auth_token=" + TOKEN,
        "Bearer " + TOKEN,
        "short",
        "a" * 513,
        None,
        {"secret": TOKEN},
    ],
)
def test_invalid_token_never_echoed_or_persisted(admin, token, capsys, caplog):
    response = admin.post("/api/v1/x-credentials", json={"token": token})
    assert response.status_code == 422
    assert TOKEN not in response.text
    assert not vault.vault().exists()
    output = capsys.readouterr()
    assert TOKEN not in output.out + output.err + caplog.text


def test_admin_csrf_and_origin_enforced(admin):
    csrf = admin.headers.pop("x-csrf-token")
    assert admin.post("/api/v1/x-credentials", json={"token": TOKEN}).status_code == 403
    admin.headers["x-csrf-token"] = csrf
    origin = admin.headers["origin"]
    admin.headers["origin"] = "https://untrusted.example"
    assert admin.post("/api/v1/x-credentials", json={"token": TOKEN}).status_code == 403
    admin.headers["origin"] = origin
    with engine().begin() as db:
        db.execute(users.update().values(role="reader"))
    assert admin.get("/api/v1/x-credentials").status_code == 403
    assert admin.post("/api/v1/x-credentials", json={"token": TOKEN}).status_code == 403
    assert admin.post("/api/v1/x-credentials/remove").status_code == 403
    assert not vault.vault().exists()


def test_failed_reload_retains_encrypted_change_and_can_retry(admin):
    service.change(actor(), TOKEN)

    def unavailable():
        raise OSError(TOKEN)

    assert manager.run_once(reload=unavailable)
    status = service.status()
    assert status["state"] == "failed" and status["safe_error_code"] == "x_social_reload_failed"
    assert TOKEN not in json.dumps(status)
    service.change(actor(), retry=True)
    assert manager.run_once(reload=lambda: None)
    assert service.status()["state"] == "ready"


def test_superseded_inflight_job_cannot_publish_status_or_destroy_latest_key(admin):
    first = service.change(actor(), TOKEN)
    job = claim("x_credentials")
    second = []

    def replacement():
        second.append(service.change(actor(), REPLACEMENT))

    manager.process(job, reload=replacement)
    assert service.status()["state"] == "queued"
    assert service.status()["revision"] == second[0]["revision"]
    assert manager.run_once(reload=lambda: None)
    assert (vault.social_directory() / "twitter_auth_token").read_text() == REPLACEMENT
    assert not (vault.vault() / (first["revision"] + ".key")).exists()


def test_manager_lease_blocks_duplicate_process_and_quota(admin):
    service.change(actor(), TOKEN)
    with engine().connect().execution_options(isolation_level="AUTOCOMMIT") as lease:
        lease.execute(sa.text("SELECT pg_advisory_lock(:key)"), {"key": manager.LEASE})
        try:
            assert not manager.run_once(reload=lambda: pytest.fail("duplicate worker ran"))
        finally:
            lease.execute(sa.text("SELECT pg_advisory_unlock(:key)"), {"key": manager.LEASE})
    assert manager.run_once(reload=lambda: None)
    for _ in range(4):
        service.change(actor(), TOKEN)
    assert admin.post("/api/v1/x-credentials", json={"token": TOKEN}).status_code == 429


def test_missing_vault_requires_new_token_and_uuid_paths_cannot_escape(admin):
    change = service.change(actor(), TOKEN)
    (vault.vault() / (change["revision"] + ".key")).unlink()
    assert service.status()["state"] == "needs_token" and not service.status()["configured"]
    assert manager.run_once(reload=lambda: None)
    with pytest.raises(ValueError):
        vault.load("../outside")


def test_runtime_bind_inode_preserved_and_docker_command_contains_no_token(admin):
    service.change(actor(), TOKEN)
    calls = []

    def run(args, **kwargs):
        if TOKEN in str(args) or TOKEN in str(kwargs.get("env")):
            pytest.fail("Synthetic credential leaked to process arguments/environment")
        assert kwargs.get("capture_output") and "shell" not in kwargs
        calls.append(args)
        from subprocess import CompletedProcess

        return CompletedProcess(args, 0, b"healthy\n", b"")

    with (
        patch.object(manager.shutil, "which", return_value="docker"),
        patch.object(manager.subprocess, "run", side_effect=run),
    ):
        assert manager.run_once()
    assert calls[0][-2:] == ["restart", "rsshub"]
    target = vault.social_directory() / "twitter_auth_token"
    inode = target.stat().st_ino
    vault.write_runtime(REPLACEMENT)
    assert target.stat().st_ino == inode


def test_rate_limit_and_manual_pause_survive_token_changes(admin):
    from datetime import timedelta

    from lantern.db.schema import now, sources

    limited = admin.post(
        "/api/v1/sources",
        json={"name": "Rate limited synthetic X", "adapter_type": "x", "url": "@fixtureaccount"},
    ).json()
    paused = admin.post(
        "/api/v1/sources",
        json={"name": "Paused synthetic X", "adapter_type": "x", "url": "@otherfixture"},
    ).json()
    deadline = now() + timedelta(hours=1)
    with engine().begin() as db:
        db.execute(
            sources.update()
            .where(sources.c.id == limited["id"])
            .values(health="rate_limited", next_due_at=deadline)
        )
        db.execute(
            sources.update()
            .where(sources.c.id == paused["id"])
            .values(enabled=False, health="paused")
        )
    assert admin.post("/api/v1/sources/" + limited["id"] + "/reconnect").status_code == 409
    for token in [TOKEN, None, REPLACEMENT]:
        service.change(actor(), token)
        assert manager.run_once(reload=lambda: None)
        rows = {str(s["id"]): s for s in admin.get("/api/v1/sources").json()}
        assert rows[limited["id"]]["health"] == "rate_limited"
        assert not rows[paused["id"]]["enabled"] and rows[paused["id"]]["health"] == "paused"


def test_exhausted_worker_job_can_be_retried(admin):
    service.change(actor(), TOKEN)
    with engine().begin() as db:
        db.execute(jobs.update().values(status="failed", safe_error_code="lease_expired"))
    assert service.status()["state"] == "failed"
    service.change(actor(), retry=True)
    assert manager.run_once(reload=lambda: None)
    assert service.status()["state"] == "ready"


def test_failed_encrypted_write_cleans_partial_generation(admin, monkeypatch):
    from pathlib import Path

    from fastapi import HTTPException

    original = Path.open

    def fail_ciphertext(self, *args, **kwargs):
        if self.suffix == ".enc":
            raise OSError("synthetic_storage_failure")
        return original(self, *args, **kwargs)

    monkeypatch.setattr(Path, "open", fail_ciphertext)
    with pytest.raises(HTTPException) as exc:
        service.change(actor(), TOKEN)
    assert exc.value.status_code == 503
    assert list(vault.vault().glob("*")) == []
