"""Admin credential changes enqueue references only, never secret job payloads."""

import uuid
from datetime import datetime, timedelta

import sqlalchemy as sa
from fastapi import HTTPException
from sqlalchemy.dialects.postgresql import insert

from lantern.db import engine
from lantern.db.schema import app_settings, jobs, now
from lantern.security import x_credentials as vault
from lantern.services.reader import record

KEY = "x_credentials"
MANAGER = "x_credential_manager"


def locked(db):
    db.execute(insert(app_settings).values(key=KEY, value={}).on_conflict_do_nothing())
    return db.scalar(
        sa.select(app_settings.c.value).where(app_settings.c.key == KEY).with_for_update()
    )


def status() -> dict:
    with engine().connect() as db:
        value = db.scalar(sa.select(app_settings.c.value).where(app_settings.c.key == KEY)) or {}
        heartbeat = db.scalar(sa.select(app_settings.c.value).where(app_settings.c.key == MANAGER))
        if value.get("revision") and value.get("state") in {"queued", "applying"}:
            last = db.execute(
                sa.select(jobs.c.status)
                .where(
                    jobs.c.kind == "x_credentials",
                    jobs.c.result["revision"].astext == value["revision"],
                )
                .order_by(jobs.c.run_after.desc())
                .limit(1)
            ).scalar()
            if last == "failed":
                value = {**value, "state": "failed", "safe_error_code": "x_social_reload_failed"}
    available = bool(
        heartbeat and datetime.fromisoformat(heartbeat["seen_at"]) > now() - timedelta(seconds=120)
    )
    if value.get("action") == "replace" and not vault.stored(value["revision"]):
        value = {**value, "state": "needs_token", "safe_error_code": "saved_x_token_unavailable"}
    return {
        "configured": value.get("action") == "replace" and value.get("state") != "needs_token"
        if value
        else vault.legacy_configured(),
        "state": value.get("state", "existing" if vault.legacy_configured() else "not_configured"),
        "revision": value.get("revision"),
        "updated_at": value.get("updated_at"),
        "safe_error_code": value.get("safe_error_code"),
        "manager_available": available,
    }


def change(actor, token: str | None = None, retry=False) -> dict:
    if token is not None:
        try:
            vault.checked_token(token)
        except ValueError:
            raise HTTPException(422, "enter_only_the_x_auth_token_value") from None
    with engine().begin() as db:
        previous = locked(db)
        recent = db.scalar(
            sa.select(sa.func.count())
            .select_from(jobs)
            .where(jobs.c.kind == "x_credentials", jobs.c.run_after > now() - timedelta(minutes=15))
        )
        if (recent or 0) >= 5:
            raise HTTPException(429, "x_credential_change_limit")
        if retry:
            if not previous.get("revision"):
                raise HTTPException(409, "no_saved_x_credential_change")
            revision, action = previous["revision"], previous["action"]
        else:
            revision, action = str(uuid.uuid4()), "replace" if token is not None else "remove"
            if token is not None:
                try:
                    vault.store(revision, token)
                except OSError:
                    raise HTTPException(503, "local_credential_storage_unavailable") from None
        db.execute(
            jobs.update()
            .where(jobs.c.kind == "x_credentials", jobs.c.status.in_(["queued", "running"]))
            .values(status="cancelled", fence=jobs.c.fence + 1)
        )
        value = {
            "revision": revision,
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
                    kind="x_credentials",
                    owner_id=actor,
                    run_after=now(),
                    idempotency_key=str(uuid.uuid4()),
                    result={"revision": revision},
                )
                .returning(jobs)
            )
            .mappings()
            .one()
        )
        record(db, actor, "x.credential." + ("retry" if retry else action), revision)
    return {"job_id": str(job["id"]), "revision": revision, "state": "queued"}
