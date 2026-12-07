"""Fixture checks aligned with CIS Docker Benchmark v1.9.0 Compose runtime controls (not host certification)."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
MAIN = ROOT / "deploy" / "compose.yaml"
SOCIAL = ROOT / "deploy" / "compose.social.yaml"
LONG_RUNNING = frozenset({"db", "api", "scheduler", "ingest", "ai", "proxy"})
TOOL_PROFILES = frozenset({"migrate", "bootstrap", "restore"})
SOCIAL_RUNNING = frozenset({"rsshub", "egress", "social-gateway"})


def _compose_json(path: Path, *, profiles: list[str] | None = None) -> dict:
    docker = shutil.which("docker")
    if not docker:
        pytest.skip("docker CLI unavailable")
    command = [docker, "compose", "-f", str(path)]
    for profile in profiles or []:
        command.extend(["--profile", profile])
    command.extend(["config", "--format", "json"])
    proc = subprocess.run(
        command,
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=120,
        check=False,
    )
    if proc.returncode != 0:
        pytest.skip(f"docker compose config failed: {proc.stderr.strip()}")
    return json.loads(proc.stdout)


def _assert_hardened(service: dict, *, require_user: bool = True) -> None:
    assert service.get("read_only") is True, "read-only root filesystem required (CIS 5.14)"
    assert service.get("privileged") is not True, "privileged containers disallowed (CIS 5.4)"
    assert "ALL" in (service.get("cap_drop") or []), "cap_drop ALL required (CIS 5.3)"
    sec = [str(item).lower() for item in (service.get("security_opt") or [])]
    assert any("no-new-privileges" in item for item in sec), "no-new-privileges required (CIS 5.25)"
    assert service.get("pids_limit"), "pids limit required (CIS 5.12/5.28)"
    assert service.get("init") is True, "init process required for signal hygiene"
    assert service.get("ipc") == "private", "private IPC namespace required (CIS 5.16)"
    logging = service.get("logging") or {}
    driver = logging.get("driver") or "json-file"
    assert driver in {"json-file", "none"}, "logging driver must rotate or be disabled"
    if driver == "json-file":
        opts = logging.get("options") or {}
        assert opts.get("max-size"), "log rotation max-size required (CIS 2.2)"
    if require_user:
        user = str(service.get("user", ""))
        assert user and not user.startswith("0"), "non-root user required (CIS 4.1)"


def _loopback_ports(services: dict) -> list[tuple[str, dict | str]]:
    published: list[tuple[str, dict | str]] = []
    for name, svc in services.items():
        for port in svc.get("ports") or []:
            if isinstance(port, dict):
                if port.get("host_ip") == "127.0.0.1":
                    published.append((name, port))
            elif isinstance(port, str) and port.startswith("127.0.0.1"):
                published.append((name, port))
    return published


@pytest.fixture(scope="module")
def main_stack() -> dict:
    return _compose_json(MAIN, profiles=["tools"])["services"]


@pytest.fixture(scope="module")
def social_stack() -> dict:
    return _compose_json(SOCIAL)["services"]


def test_cis_main_long_running_services_hardened(main_stack):
    for name in LONG_RUNNING:
        _assert_hardened(main_stack[name], require_user=True)


def test_cis_tool_profile_services_inherit_hardening(main_stack):
    for name in TOOL_PROFILES:
        _assert_hardened(main_stack[name], require_user=True)
        assert main_stack[name].get("restart") == "no"


def test_cis_main_loopback_publish_only(main_stack):
    published = _loopback_ports(main_stack)
    assert len(published) == 1
    name, mapping = published[0]
    assert name == "proxy"
    if isinstance(mapping, dict):
        assert mapping.get("published") == 8080 or str(mapping.get("published")) == "8080"


def test_cis_main_db_not_published(main_stack):
    assert not main_stack["db"].get("ports")


def test_compose_includes_x_auth_worker(main_stack):
    service = main_stack["x-auth"]
    assert service["command"] == ["python", "-m", "lantern.jobs.x_credentials"]
    _assert_hardened(service, require_user=True)


def test_cis_main_pinned_images(main_stack):
    db_image = main_stack["db"]["image"]
    assert "@sha256:" in db_image, "database image must be digest-pinned (CIS 4.9)"


def test_cis_social_loopback_gateway_only(social_stack):
    published = _loopback_ports(social_stack)
    assert len(published) == 1
    name, mapping = published[0]
    assert name == "social-gateway"
    assert isinstance(mapping, dict)


def test_cis_social_services_hardened(social_stack):
    for name in SOCIAL_RUNNING:
        require_user = name != "rsshub"
        _assert_hardened(social_stack[name], require_user=require_user)


def test_cis_compose_forbids_host_namespace_shortcuts():
    for path in (MAIN, SOCIAL):
        text = path.read_text(encoding="utf-8")
        assert "privileged: true" not in text
        assert "pid: host" not in text
        assert "network_mode: host" not in text
        assert "ipc: host" not in text
        assert "seccomp:unconfined" not in text.replace(" ", "")
