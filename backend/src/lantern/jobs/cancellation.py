"""Cooperative abort when an owner cancels a running AI job."""

from __future__ import annotations

import sqlalchemy as sa

from lantern.db import engine
from lantern.db.schema import jobs


def should_abort_job(job: dict) -> bool:
    """True when the worker should drop an in-flight provider HTTP request."""
    job_id = job.get("id")
    if not job_id:
        return False
    expected_fence = job.get("fence")
    with engine().connect() as db:
        row = db.execute(sa.select(jobs.c.status, jobs.c.fence).where(jobs.c.id == job_id)).first()
    if not row:
        return True
    status, fence = row
    if status != "running":
        return True
    if expected_fence is not None and fence != expected_fence:
        return True
    return False
