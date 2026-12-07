"""One-command disposable PostgreSQL + API + real-browser fixture workflow."""

from __future__ import annotations

import json
import os
import re
import secrets
import shutil
import socket
import subprocess
import sys
import time
from datetime import UTC, datetime, timedelta
from email.utils import format_datetime
from pathlib import Path
from tempfile import TemporaryDirectory

import httpx
import sqlalchemy as sa
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
sys.path.insert(0, str(BACKEND / "src"))
sys.path.insert(0, str(ROOT / "scripts"))

from lantern.db import engine
from lantern.db.schema import jobs, metadata, now, sources, users
from lantern.ingestion.fetch import Response
from lantern.jobs.worker import run_once
from lantern.security.auth import hasher
from lantern.services.reader import add_source, enqueue
from lantern.domain.youtube import feed_url
from lantern.testing.db_guard import ALLOWED_HOSTS, assert_disposable_test_database

url = sa.engine.make_url(os.environ["DATABASE_URL"])
name = url.database or ""
if url.host not in ALLOWED_HOSTS or not re.fullmatch(
    r"lantern_test_[A-Za-z0-9_]+", name
):
    raise SystemExit("Select an explicitly disposable lantern_test_* database")
port = int(os.getenv("LANTERN_TEST_PORT", "8082"))
origin = f"http://127.0.0.1:{port}"
with socket.socket() as probe:
    if probe.connect_ex(("127.0.0.1", port)) == 0:
        raise SystemExit("Test port is occupied; select another LANTERN_TEST_PORT")
for key in ("LANTERN_DATABASE_URL_FILE", "LANTERN_MAINTENANCE_DATABASE_URL_FILE"):
    os.environ.pop(key, None)
os.environ["LANTERN_TEST_MODE"] = "1"
os.environ["LANTERN_ORIGIN"] = origin
with create_engine(
    url.set(database="postgres"), isolation_level="AUTOCOMMIT"
).connect() as db:
    if not db.scalar(
        sa.text("SELECT 1 FROM pg_database WHERE datname=:name"), {"name": name}
    ):
        db.execute(sa.text(f'CREATE DATABASE "{name}"'))
assert_disposable_test_database()
command.upgrade(Config(str(BACKEND / "alembic.ini")), "head")

password = secrets.token_urlsafe(24)


def seed(spec: str) -> None:
    with engine().begin() as db:
        tables = ", ".join('"' + t.name + '"' for t in metadata.sorted_tables)
        db.execute(sa.text(f"TRUNCATE {tables} CASCADE"))
        actor = db.scalar(
            users.insert()
            .values(
                username="analyst", password_hash=hasher.hash(password), role="admin"
            )
            .returning(users.c.id)
        )
    source = add_source(
        {
            "name": "Lantern test advisories",
            "url": "https://example.org/fixture.xml",
            "adapter_type": "rss",
            "interval_seconds": 900,
        },
        actor,
    )
    reports = [
        (
            "Identity infrastructure advisory",
            "A synthetic report about identity infrastructure.",
        ),
        (
            "گزارش آزمایشی امنیت امروز",
            "این یک گزارش ساختگی برای بررسی متن فارسی است. CVE-2026-12345 و "
            "https://example.org/advisory باید درست نمایش داده شوند.\n\n"
            "بند دوم گزارش برای آزمون خوانایی و ترتیب متن است.",
        ),
        (
            "Incident response lessons from a tabletop exercise",
            "A synthetic tabletop exercise covering containment.",
        ),
    ]
    xml = (
        "<rss><channel>"
        + "".join(
            f"<item><guid>fixture-{i}</guid><pubDate>{format_datetime(datetime.now(UTC))}</pubDate>"
            f"<title>{title}</title><link>https://example.org/reports/{i}</link>"
            f"<description>{text}</description></item>"
            for i, (title, text) in enumerate(reports)
        )
        + "</channel></rss>"
    )
    enqueue("ingest", actor, source_id=source["id"])
    ingest_feed = lambda *_: Response(200, xml.encode(), {})
    if not run_once(fetcher=ingest_feed):
        raise SystemExit("Browser seed ingest did not run")
    with engine().begin() as db:
        db.execute(
            sources.update()
            .where(sources.c.id == source["id"])
            .values(next_due_at=now() + timedelta(days=30))
        )
        db.execute(
            jobs.delete().where(
                jobs.c.status == "queued",
                jobs.c.kind == "ingest",
                jobs.c.source_id == source["id"],
            )
        )
    if spec == "x-auth.spec.ts":
        add_source(
            {
                "name": "Browser X fixture",
                "url": "https://x.com/bleepincomputer",
                "adapter_type": "x",
                "interval_seconds": 900,
            },
            actor,
        )


def stop_process(process: subprocess.Popen) -> None:
    if process.poll() is None:
        process.terminate()
    try:
        process.wait(timeout=5)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait(timeout=5)


def wait_http_ready(process: subprocess.Popen) -> None:
    with httpx.Client(timeout=1, trust_env=False) as client:
        for _ in range(60):
            if process.poll() is not None:
                break
            try:
                if client.get(f"{origin}/api/v1/health/ready").status_code == 200:
                    return
            except httpx.HTTPError:
                pass
            time.sleep(0.25)
    raise SystemExit("Lantern did not start for browser tests")


def run_spec(spec: Path, node: str, env: dict[str, str]) -> int:
    args = [
        node,
        str(ROOT / "frontend/node_modules/@playwright/test/cli.js"),
        "test",
        rf"(^|[\\/]){re.escape(spec.name)}$",
        "--output",
        f"test-results/{spec.stem}",
    ]
    if spec.name != "youtube.spec.ts":
        return subprocess.call(args, cwd=ROOT / "frontend", env=env)
    body = (BACKEND / "tests/fixtures/youtube_channel.atom").read_bytes()
    expected_url = feed_url("UC0123456789abcdefghijkl")

    def fetch_channel(request_url: str, *_validators) -> Response:
        if request_url != expected_url:
            raise AssertionError("Browser test requested an unexpected YouTube feed")
        return Response(200, body, {})

    browser = subprocess.Popen(args, cwd=ROOT / "frontend", env=env)
    try:
        while browser.poll() is None:
            run_once("preview", fetcher=fetch_channel)
            run_once("ingest", fetcher=fetch_channel)
            time.sleep(0.1)
        return browser.wait()
    finally:
        stop_process(browser)


def main() -> None:
    node = shutil.which("node")
    if not node:
        raise SystemExit("Node.js is required")
    spec_paths = sorted((ROOT / "frontend/e2e").glob("*.spec.ts"))
    wanted = {
        part.strip()
        for part in os.getenv("LANTERN_BROWSER_SPECS", "").split(",")
        if part.strip()
    }
    if wanted:
        spec_paths = [path for path in spec_paths if path.name in wanted]
    if not spec_paths or wanted - {path.name for path in spec_paths}:
        raise SystemExit("No matching browser specs or unknown spec names")

    local = ROOT / ".local"
    local.mkdir(exist_ok=True)
    with TemporaryDirectory(prefix="browser-test-", dir=local) as directory:
        scratch = Path(directory)
        credentials = scratch / "credentials.json"
        credentials.write_text(
            json.dumps({"username": "analyst", "password": password}), encoding="utf-8"
        )
        credentials.chmod(0o600)
        inherited = (
            "PATH",
            "SYSTEMROOT",
            "PATHEXT",
            "WINDIR",
            "TEMP",
            "TMP",
            "USERPROFILE",
            "HOME",
            "APPDATA",
            "LOCALAPPDATA",
            "PROGRAMFILES",
            "PROGRAMFILES(X86)",
            "COMSPEC",
            "LANTERN_BROWSER_CHANNEL",
            "PLAYWRIGHT_BROWSERS_PATH",
        )
        env = {key: os.environ[key] for key in inherited if key in os.environ}
        env.update(
            DATABASE_URL=os.environ["DATABASE_URL"],
            LANTERN_SOCIAL_DIR=str(scratch / "social"),
            LANTERN_TEST_PYTHON=sys.executable,
            LANTERN_E2E_CREDENTIALS_FILE=str(credentials),
            LANTERN_ORIGIN=origin,
            PYTHONPATH=str(BACKEND / "src"),
            LANTERN_AI_PROVIDER="disabled",
            LANTERN_TEST_MODE="1",
        )
        if os.name == "nt":
            env.setdefault("LANTERN_BROWSER_CHANNEL", "msedge")
        flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
        server = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "uvicorn",
                "lantern.api.main:app",
                "--host",
                "127.0.0.1",
                "--port",
                str(port),
                "--no-access-log",
            ],
            cwd=ROOT,
            env=env,
            creationflags=flags,
        )
        try:
            wait_http_ready(server)
            failures = []
            for spec in spec_paths:
                seed(spec.name)
                if run_spec(spec, node, env):
                    failures.append(spec.name)
            if failures:
                raise SystemExit("Failing browser specs: " + ", ".join(failures))
        finally:
            stop_process(server)
    print("Isolated browser workflow passed.")


if __name__ == "__main__":
    main()
