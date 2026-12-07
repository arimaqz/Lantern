"""Local host control for the fixed RSSHub Compose project. Web routes never call this."""

import os
import shutil
import subprocess
from datetime import timedelta

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import SQLAlchemyError

from lantern.db import engine
from lantern.db.schema import app_settings, jobs, now
from lantern.jobs.worker import claim, lock_job
from lantern.jobs.x_credentials import LEASE
from lantern.security import x_credentials as vault
from lantern.services.maintenance_fence import is_active
from lantern.services.social_stack import KEY, MANAGER

_NO_WINDOW = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0


def heartbeat() -> None:
    value = {"seen_at": now().isoformat()}
    with engine().begin() as db:
        db.execute(
            insert(app_settings)
            .values(key=MANAGER, value=value)
            .on_conflict_do_update(index_elements=[app_settings.c.key], set_={"value": value})
        )


def _env() -> dict:
    env = os.environ.copy()
    env.pop("TWITTER_AUTH_TOKEN", None)
    env["LANTERN_SOCIAL_DIR"] = str(vault.social_directory())
    return env


def start_stack() -> None:
    script = vault.ROOT / "scripts" / "Start-Social.ps1"
    powershell = shutil.which("powershell") or shutil.which("pwsh")
    if not powershell or not script.is_file():
        raise OSError("social_service_unavailable")
    result = subprocess.run(
        [powershell, "-NoProfile", "-NonInteractive", "-File", str(script)],
        env=_env(),
        cwd=vault.ROOT,
        capture_output=True,
        timeout=180,
        creationflags=_NO_WINDOW,
    )
    if result.returncode:
        raise OSError("social_service_unavailable")


def stop_stack() -> None:
    docker = shutil.which("docker")
    if not docker:
        raise OSError("social_service_unavailable")
    result = subprocess.run(
        [docker, "compose", "-f", str(vault.ROOT / "deploy" / "compose.social.yaml"), "stop"],
        env=_env(),
        cwd=vault.ROOT,
        capture_output=True,
        timeout=45,
        creationflags=_NO_WINDOW,
    )
    if result.returncode:
        raise OSError("social_service_unavailable")


def _apply(action: str, start=start_stack, stop=stop_stack) -> None:
    if action == "start":
        start()
    elif action == "stop":
        stop()
    else:
        raise OSError("social_service_unavailable")


def process(job, start=start_stack, stop=stop_stack) -> None:
    action = job["result"]["action"]
    try:
        with engine().begin() as db:
            if not lock_job(db, job):
                return
            db.execute(
                app_settings.update()
                .where(app_settings.c.key == KEY)
                .values(
                    value={
                        "action": action,
                        "state": "running",
                        "updated_at": now().isoformat(),
                        "safe_error_code": None,
                    }
                )
            )
            db.execute(
                jobs.update()
                .where(jobs.c.id == job["id"], jobs.c.fence == job["fence"])
                .values(lease_expires_at=now() + timedelta(seconds=600))
            )
        _apply(action, start, stop)
    except (OSError, subprocess.TimeoutExpired):
        with engine().begin() as db:
            if not lock_job(db, job):
                return
            db.execute(
                app_settings.update()
                .where(app_settings.c.key == KEY)
                .values(
                    value={
                        "action": action,
                        "state": "failed",
                        "updated_at": now().isoformat(),
                        "safe_error_code": "social_service_unavailable",
                    }
                )
            )
            db.execute(
                jobs.update()
                .where(jobs.c.id == job["id"])
                .values(
                    status="failed",
                    finished_at=now(),
                    safe_error_code="social_service_unavailable",
                )
            )
        return
    with engine().begin() as db:
        if not lock_job(db, job):
            return
        db.execute(
            app_settings.update()
            .where(app_settings.c.key == KEY)
            .values(
                value={
                    "action": action,
                    "state": "ready",
                    "updated_at": now().isoformat(),
                    "safe_error_code": None,
                }
            )
        )
        db.execute(
            jobs.update()
            .where(jobs.c.id == job["id"])
            .values(status="succeeded", finished_at=now())
        )


def run_once(start=start_stack, stop=stop_stack) -> bool:
    with engine().connect().execution_options(isolation_level="AUTOCOMMIT") as lease:
        if not lease.scalar(sa.text("SELECT pg_try_advisory_lock(:key)"), {"key": LEASE}):
            return False
        try:
            heartbeat()
            with engine().connect() as db:
                if is_active(db):
                    return False
            job = claim("social_stack")
            if job:
                process(job, start, stop)
            heartbeat()
            return bool(job)
        except SQLAlchemyError:
            return False
        finally:
            lease.execute(sa.text("SELECT pg_advisory_unlock(:key)"), {"key": LEASE})


def main() -> None:
    import time

    while True:
        try:
            if run_once():
                continue
        except (SQLAlchemyError, OSError):
            pass
        time.sleep(3)
