"""Opt-in local host manager. Web routes never invoke Docker or decrypt stored credentials."""

import os
import shutil
import subprocess
import time

import sqlalchemy as sa
from cryptography.exceptions import InvalidTag
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import SQLAlchemyError

from lantern.db import engine
from lantern.db.schema import app_settings, jobs, now, sources
from lantern.jobs.worker import claim, lock_job
from lantern.security import x_credentials as vault
from lantern.services.x_credentials import KEY, MANAGER, locked

LEASE = 753198240119


def heartbeat():
    value = {"seen_at": now().isoformat()}
    with engine().begin() as db:
        db.execute(
            insert(app_settings)
            .values(key=MANAGER, value=value)
            .on_conflict_do_update(index_elements=[app_settings.c.key], set_={"value": value})
        )


def reload_social() -> None:
    docker = shutil.which("docker")
    if not docker:
        raise OSError("social_service_unavailable")
    env = os.environ.copy()
    env.pop("TWITTER_AUTH_TOKEN", None)
    env["LANTERN_SOCIAL_DIR"] = str(vault.social_directory())
    command = [docker, "compose", "-f", str(vault.ROOT / "deploy/compose.social.yaml")]
    # Fixed service and command only. No token in argv, environment, output or logs.
    result = subprocess.run(
        [*command, "restart", "rsshub"],
        env=env,
        capture_output=True,
        timeout=45,
        creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
    )
    if result.returncode:
        raise OSError("social_service_unavailable")
    deadline = time.monotonic() + 40
    while time.monotonic() < deadline:
        result = subprocess.run(
            [*command, "ps", "--format", "{{.Health}}", "rsshub"],
            env=env,
            capture_output=True,
            timeout=3,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
        )
        if result.returncode == 0 and result.stdout.strip() == b"healthy":
            return
        time.sleep(1)
    raise TimeoutError("social_service_unavailable")


def process(job, reload=reload_social):
    revision = job["result"]["revision"]
    try:
        with engine().begin() as db:
            value = locked(db)
            if not lock_job(db, job):
                return
            if value.get("revision") != revision:
                return
            token = vault.load(revision) if value["action"] == "replace" else ""
            vault.write_runtime(token)
            del token
            db.execute(
                app_settings.update()
                .where(app_settings.c.key == KEY)
                .values(value={**value, "state": "applying", "safe_error_code": None})
            )
        reload()  # Never run a process/network call inside a DB transaction.
    except (OSError, ValueError, InvalidTag, subprocess.TimeoutExpired):
        with engine().begin() as db:
            value = locked(db)
            if not lock_job(db, job):
                return
            if value.get("revision") != revision:
                return
            db.execute(
                app_settings.update()
                .where(app_settings.c.key == KEY)
                .values(
                    value={**value, "state": "failed", "safe_error_code": "x_social_reload_failed"}
                )
            )
            db.execute(
                jobs.update()
                .where(jobs.c.id == job["id"])
                .values(
                    status="failed", finished_at=now(), safe_error_code="x_social_reload_failed"
                )
            )
        return
    with engine().begin() as db:
        value = locked(db)
        if not lock_job(db, job):
            return
        if value.get("revision") != revision:
            return
        removed = value["action"] == "remove"
        db.execute(
            app_settings.update()
            .where(app_settings.c.key == KEY)
            .values(
                value={**value, "state": "removed" if removed else "ready", "safe_error_code": None}
            )
        )
        db.execute(
            jobs.update()
            .where(jobs.c.id == job["id"])
            .values(status="succeeded", finished_at=now())
        )
        if removed:
            db.execute(
                sources.update()
                .where(
                    sources.c.adapter_type == "x",
                    sources.c.enabled.is_(True),
                    sources.c.archived.is_(False),
                    sources.c.health != "rate_limited",
                )
                .values(health="auth_required", safe_error_code="x_auth_required")
            )
        if not removed:
            db.execute(
                sources.update()
                .where(
                    sources.c.adapter_type == "x",
                    sources.c.enabled.is_(True),
                    sources.c.archived.is_(False),
                    sources.c.health == "auth_required",
                )
                .values(health="unverified", safe_error_code=None, next_due_at=now())
            )
        vault.prune(None if removed else revision)


def run_once(reload=reload_social) -> bool:
    # Global session lease serializes credential/runtime updates across managers.
    with engine().connect().execution_options(isolation_level="AUTOCOMMIT") as lease:
        if not lease.scalar(sa.text("SELECT pg_try_advisory_lock(:key)"), {"key": LEASE}):
            return False
        try:
            heartbeat()
            job = claim("x_credentials")
            if job:
                process(job, reload)
            heartbeat()
            return bool(job)
        finally:
            lease.execute(sa.text("SELECT pg_advisory_unlock(:key)"), {"key": LEASE})


def main():
    from lantern.jobs.social_stack import run_once as run_social

    while True:
        try:
            worked = run_once() or run_social()
            if worked:
                continue
        except (SQLAlchemyError, OSError):
            # No exception text/locals: diagnostic output must never include secrets.
            pass
        time.sleep(3)


if __name__ == "__main__":
    main()
