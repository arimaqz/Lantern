"""Admin requests to start or stop the local RSSHub stack. Routes never call Docker."""

import ipaddress
import json
import uuid
from datetime import datetime, timedelta
from urllib.parse import urlsplit

import httpx
import sqlalchemy as sa
from fastapi import HTTPException
from sqlalchemy.dialects.postgresql import insert

from lantern.db import engine
from lantern.db.schema import app_settings, jobs, now
from lantern.runtime_social import resolve_rsshub_key_file, resolve_rsshub_url
from lantern.services.maintenance_fence import is_active
from lantern.services.reader import record

KEY = "social_stack"
MANAGER = "social_stack_manager"


def locked(db):
    db.execute(insert(app_settings).values(key=KEY, value={}).on_conflict_do_nothing())
    return db.scalar(
        sa.select(app_settings.c.value).where(app_settings.c.key == KEY).with_for_update()
    )


def gateway_target() -> str | None:
    base = resolve_rsshub_url()
    parts = urlsplit(base)
    try:
        allowed = ipaddress.ip_address(parts.hostname or "").is_loopback
    except ValueError:
        allowed = parts.hostname in {"localhost", "host.docker.internal", "social-gateway"}
    if (
        not allowed
        or parts.scheme not in {"http", "https"}
        or parts.username
        or parts.password
        or parts.path
        or parts.query
        or parts.fragment
    ):
        return None
    return base


def probe_health() -> str:
    """Bounded loopback check. The gateway key is not returned or logged."""
    if not resolve_rsshub_key_file():
        return "setup_required"
    base = gateway_target()
    if not base:
        return "invalid_endpoint"
    try:
        from pathlib import Path

        key = Path(resolve_rsshub_key_file()).read_text(encoding="utf-8").strip()
    except OSError:
        return "setup_required"
    if not key or len(key) > 4096 or any(c.isspace() for c in key):
        return "setup_required"
    try:
        response = httpx.get(
            base + "/health",
            headers={"Authorization": "Bearer " + key, "Accept-Encoding": "identity"},
            timeout=httpx.Timeout(3, connect=2),
            follow_redirects=False,
            trust_env=False,
        )
    except httpx.HTTPError:
        return "unreachable"
    if response.status_code in {301, 302, 303, 307, 308}:
        return "unreachable"
    if response.status_code == 401:
        return "key_rejected"
    if response.status_code != 200 or len(response.content) > 256:
        return "unreachable"
    try:
        body = json.loads(response.content)
    except json.JSONDecodeError:
        return "unreachable"
    return "healthy" if body.get("code") == "ready" else "unreachable"


def status() -> dict:
    with engine().connect() as db:
        value = db.scalar(sa.select(app_settings.c.value).where(app_settings.c.key == KEY)) or {}
        heartbeat = db.scalar(sa.select(app_settings.c.value).where(app_settings.c.key == MANAGER))
        if value.get("state") in {"queued", "running"}:
            last = db.execute(
                sa.select(jobs.c.status)
                .where(jobs.c.kind == "social_stack")
                .order_by(jobs.c.run_after.desc())
                .limit(1)
            ).scalar()
            if last == "failed":
                value = {
                    **value,
                    "state": "failed",
                    "safe_error_code": "social_service_unavailable",
                }
    available = bool(
        heartbeat and datetime.fromisoformat(heartbeat["seen_at"]) > now() - timedelta(seconds=120)
    )
    health = probe_health()
    # A failed start can leave an error after the gateway is already answering.
    if health == "healthy" and value.get("state") == "failed":
        with engine().begin() as db:
            current = locked(db)
            if current.get("state") == "failed":
                db.execute(
                    app_settings.update()
                    .where(app_settings.c.key == KEY)
                    .values(
                        value={
                            **current,
                            "state": "ready",
                            "safe_error_code": None,
                            "updated_at": now().isoformat(),
                        }
                    )
                )
        value = {**value, "state": "ready", "safe_error_code": None}
    operation = None
    if value.get("state") in {"queued", "running"}:
        operation = "starting" if value.get("action") == "start" else "stopping"
    elif value.get("state") == "failed":
        operation = "failed"
    return {
        "health": health,
        "operation": operation,
        "url": gateway_target(),
        "manager_available": available,
        "safe_error_code": value.get("safe_error_code"),
    }


def request(actor, action: str) -> dict:
    if action not in {"start", "stop"}:
        raise HTTPException(422, "unsupported_social_action")
    with engine().begin() as db:
        if is_active(db):
            raise HTTPException(503, "maintenance_paused")
        locked(db)
        recent = db.scalar(
            sa.select(sa.func.count())
            .select_from(jobs)
            .where(
                jobs.c.kind == "social_stack",
                jobs.c.status.in_(["queued", "running", "succeeded"]),
                jobs.c.run_after > now() - timedelta(minutes=15),
            )
        )
        if (recent or 0) >= 5:
            raise HTTPException(429, "social_stack_change_limit")
        db.execute(
            jobs.update()
            .where(jobs.c.kind == "social_stack", jobs.c.status.in_(["queued", "running"]))
            .values(status="cancelled", fence=jobs.c.fence + 1)
        )
        value = {
            "action": action,
            "state": "queued",
            "updated_at": now().isoformat(),
            "safe_error_code": None,
        }
        db.execute(app_settings.update().where(app_settings.c.key == KEY).values(value=value))
        job = (
            db.execute(
                jobs.insert()
                .values(
                    kind="social_stack",
                    owner_id=actor,
                    run_after=now(),
                    idempotency_key=str(uuid.uuid4()),
                    result={"action": action},
                )
                .returning(jobs)
            )
            .mappings()
            .one()
        )
        record(db, actor, "social." + action, str(job["id"]))
    return {"job_id": str(job["id"]), "state": "queued"}
