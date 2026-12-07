from datetime import datetime
from zoneinfo import ZoneInfo

import sqlalchemy as sa

from lantern.db import engine
from lantern.db.schema import briefing_schedules, jobs, now
from lantern.domain.schedules import digest_window_start, next_slot
from lantern.services.reader import create_briefing


def queue_due() -> int:
    count = 0
    with engine().begin() as db:
        due = (
            db.execute(
                sa.select(briefing_schedules)
                .where(
                    briefing_schedules.c.enabled.is_(True),
                    briefing_schedules.c.next_due_at <= now(),
                )
                .with_for_update(skip_locked=True)
            )
            .mappings()
            .all()
        )
        for schedule in due:
            db.execute(
                jobs.insert().values(
                    kind="briefing",
                    owner_id=schedule["owner_id"],
                    schedule_id=schedule["id"],
                    run_after=schedule["next_due_at"],
                    result={"window_end": schedule["next_due_at"].isoformat()},
                    idempotency_key=f"digest:{schedule['id']}:{schedule['next_due_at'].isoformat()}",
                )
            )
            due_at = next_slot(
                now(),
                schedule["timezone"],
                schedule["hour"],
                schedule["minute"],
                schedule["frequency"],
            )
            db.execute(
                briefing_schedules.update()
                .where(briefing_schedules.c.id == schedule["id"])
                .values(next_due_at=due_at)
            )
            count += 1
    return count


def generate_digest(job: dict, lock_job) -> None:
    with engine().begin() as db:
        schedule = (
            db.execute(
                sa.select(briefing_schedules)
                .where(briefing_schedules.c.id == job["schedule_id"])
                .with_for_update()
            )
            .mappings()
            .one()
        )
        if not schedule["enabled"] or not lock_job(db, job):
            return
        end = datetime.fromisoformat(job["result"]["window_end"])
        local_end = end.astimezone(ZoneInfo(schedule["timezone"]))
        start = digest_window_start(local_end, schedule["frequency"])
        result = create_briefing(job["owner_id"], start, end, connection=db)
        db.execute(
            jobs.update()
            .where(jobs.c.id == job["id"])
            .values(
                status="succeeded", finished_at=now(), result={"briefing_id": str(result["id"])}
            )
        )
