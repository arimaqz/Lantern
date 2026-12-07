import uuid
from datetime import timedelta

import sqlalchemy as sa
from fastapi import HTTPException

from lantern.db import engine
from lantern.db.schema import briefing_schedules, jobs, now, previews
from lantern.domain.schedules import next_slot
from lantern.jobs.worker import AI_KINDS
from lantern.services.reader import record

_CANCELLABLE_KINDS = frozenset({"preview", *AI_KINDS})


def preview_source(url: str, owner, adapter_type: str = "rss") -> dict:
    with engine().begin() as db:
        recent = db.scalar(
            sa.select(sa.func.count())
            .select_from(previews)
            .where(
                previews.c.owner_id == owner, previews.c.created_at > now() - timedelta(minutes=15)
            )
        )
        if (recent or 0) >= 20:
            raise HTTPException(429, "preview_rate_limited")
        identity = db.scalar(
            previews.insert()
            .values(owner_id=owner, url=url, adapter_type=adapter_type, created_at=now())
            .returning(previews.c.id)
        )
        job = (
            db.execute(
                jobs.insert()
                .values(
                    kind="preview",
                    preview_id=identity,
                    owner_id=owner,
                    idempotency_key=str(uuid.uuid4()),
                    run_after=now(),
                )
                .returning(jobs)
            )
            .mappings()
            .one()
        )
        record(db, owner, "source.preview", identity)
        return dict(job)


def cancel_job(identity, owner, is_admin: bool) -> dict:
    with engine().begin() as db:
        job = (
            db.execute(sa.select(jobs).where(jobs.c.id == identity).with_for_update())
            .mappings()
            .first()
        )
        if not job or job["kind"] not in _CANCELLABLE_KINDS:
            raise HTTPException(404, "job_not_found")
        if job["owner_id"] != owner and not is_admin:
            raise HTTPException(404, "job_not_found")
        if job["status"] in {"queued", "running"}:
            job = (
                db.execute(
                    jobs.update()
                    .where(jobs.c.id == identity)
                    .values(
                        status="cancelled",
                        fence=jobs.c.fence + 1,
                        finished_at=now(),
                        lease_expires_at=None,
                        result=None,
                        safe_error_code=None,
                    )
                    .returning(jobs)
                )
                .mappings()
                .one()
            )
            if job["kind"] == "preview":
                record(db, owner, "source.preview.cancel", identity)
            elif job["kind"] in AI_KINDS:
                record(db, owner, "ai.cancel", identity)
        return dict(job)


def cancel_preview(identity, owner, is_admin: bool) -> dict:
    return cancel_job(identity, owner, is_admin)


def add_schedule(owner, data: dict) -> dict:
    due = next_slot(now(), data["timezone"], data["hour"], data["minute"], data["frequency"])
    with engine().begin() as db:
        count = db.scalar(
            sa.select(sa.func.count())
            .select_from(briefing_schedules)
            .where(briefing_schedules.c.owner_id == owner)
        )
        if (count or 0) >= 20:
            raise HTTPException(429, "schedule_limit")
        result = (
            db.execute(
                briefing_schedules.insert()
                .values(owner_id=owner, next_due_at=due, **data)
                .returning(briefing_schedules)
            )
            .mappings()
            .one()
        )
        record(db, owner, "schedule.create", result["id"])
        return dict(result)


def list_schedules(owner) -> list[dict]:
    with engine().connect() as db:
        return [
            dict(r)
            for r in db.execute(
                sa.select(briefing_schedules)
                .where(briefing_schedules.c.owner_id == owner)
                .order_by(briefing_schedules.c.next_due_at)
            ).mappings()
        ]


def toggle_schedule(owner, identity, enabled: bool) -> dict:
    with engine().begin() as db:
        result = (
            db.execute(
                briefing_schedules.update()
                .where(briefing_schedules.c.id == identity, briefing_schedules.c.owner_id == owner)
                .values(enabled=enabled)
                .returning(briefing_schedules)
            )
            .mappings()
            .first()
        )
        if not result:
            raise HTTPException(404, "schedule_not_found")
        if enabled:
            due = next_slot(
                now(), result["timezone"], result["hour"], result["minute"], result["frequency"]
            )
            db.execute(
                briefing_schedules.update()
                .where(briefing_schedules.c.id == identity)
                .values(next_due_at=due)
            )
        else:
            db.execute(
                jobs.update()
                .where(jobs.c.schedule_id == identity, jobs.c.status.in_(["queued", "running"]))
                .values(
                    status="cancelled",
                    fence=jobs.c.fence + 1,
                    finished_at=now(),
                    lease_expires_at=None,
                )
            )
        record(db, owner, "schedule.update", identity)
        refreshed = (
            db.execute(
                sa.select(briefing_schedules).where(
                    briefing_schedules.c.id == identity,
                    briefing_schedules.c.owner_id == owner,
                )
            )
            .mappings()
            .one()
        )
        return dict(refreshed)
