"""Periodic watchlist matching."""

from __future__ import annotations

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import insert

from lantern.db import engine
from lantern.db.schema import jobs, now
from lantern.services.watchlist_matching import run_matching


def process_watchlist_match(job: dict, lock_job_fn) -> None:
    inserted = run_matching(gate=lambda db: lock_job_fn(db, job))
    with engine().begin() as db:
        if lock_job_fn(db, job):
            db.execute(
                jobs.update()
                .where(jobs.c.id == job["id"])
                .values(
                    status="succeeded",
                    finished_at=now(),
                    result={"inserted": inserted},
                )
            )


def queue_watchlist_match() -> int:
    tick = int(now().timestamp()) // (15 * 60)
    key = f"watchlist_match:tick:{tick}"
    with engine().begin() as db:
        active = db.scalar(
            sa.select(jobs.c.id).where(
                jobs.c.kind == "watchlist_match",
                jobs.c.status.in_(["queued", "running"]),
            )
        )
        if active:
            return 0
        inserted = db.scalar(
            insert(jobs)
            .values(kind="watchlist_match", run_after=now(), idempotency_key=key)
            .on_conflict_do_nothing()
            .returning(jobs.c.id)
        )
        return 1 if inserted else 0
