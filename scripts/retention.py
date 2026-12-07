"""Preview retention; deletion requires an explicit --apply on an operator-selected DB."""
import argparse
from datetime import timedelta

import sqlalchemy as sa

from lantern.db import engine
from lantern.db.schema import items, jobs, now, previews, runs, sessions

parser = argparse.ArgumentParser()
parser.add_argument("--apply", action="store_true")
args = parser.parse_args()
# This initial safe maintenance pass removes transient records only. Article/saved/
# revision/briefing retention needs an operator-approved dependency-aware purge.
policies = [
    (sessions, sessions.c.expires_at < now()),
    (runs, runs.c.finished_at < now()-timedelta(days=30)),
    (jobs, sa.and_(jobs.c.status.in_(["succeeded","failed","cancelled"]), jobs.c.finished_at < now()-timedelta(days=30))),
    (previews, sa.and_(previews.c.created_at < now()-timedelta(days=30), ~sa.exists(sa.select(jobs.c.id).where(jobs.c.preview_id == previews.c.id)))),
]
with engine().begin() as db:
    for table, condition in policies:
        count = db.scalar(sa.select(sa.func.count()).select_from(table).where(condition))
        print(f"{table.name}: {count} eligible records; {'deleting' if args.apply else 'preview only'}")
        if args.apply:
            # FK references from retained run diagnostics deliberately prevent unsafe job removal.
            if table is jobs:
                condition = sa.and_(condition, ~sa.exists(sa.select(runs.c.id).where(runs.c.job_id == jobs.c.id)))
            db.execute(table.delete().where(condition))
    print(f"Article count: {db.scalar(sa.select(sa.func.count()).select_from(items))}; articles are preserved.")
