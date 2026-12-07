"""One shared queue for local model work, with each person's own place in it."""

import sqlalchemy as sa

from lantern.db import engine
from lantern.db.schema import items, jobs
from lantern.jobs.worker import AI_KINDS

_LABELS = {
    "summary": "Report summary",
    "daily_summary": "Today's summary",
    "relationships": "Story grouping",
}


def _label(kind: str, title: str | None, mine: bool) -> str:
    base = _LABELS.get(kind, "AI request")
    if not mine or not title:
        return base
    short = " ".join(title.split())
    if len(short) > 80:
        short = short[:79].rstrip() + "…"
    return f"{base}: {short}"


def for_user(user_id) -> dict:
    with engine().connect() as db:
        rows = (
            db.execute(
                sa.select(
                    jobs.c.id,
                    jobs.c.kind,
                    jobs.c.owner_id,
                    jobs.c.status,
                    jobs.c.item_id,
                    items.c.title,
                )
                .outerjoin(items, items.c.id == jobs.c.item_id)
                .where(jobs.c.kind.in_(AI_KINDS), jobs.c.status.in_(["queued", "running"]))
                .order_by(
                    sa.case((jobs.c.status == "running", 0), else_=1),
                    jobs.c.run_after,
                    jobs.c.id,
                )
            )
            .mappings()
            .all()
        )
    yours = []
    for position, row in enumerate(rows, start=1):
        mine = row["owner_id"] is not None and str(row["owner_id"]) == str(user_id)
        if not mine:
            continue
        entry = {
            "id": str(row["id"]),
            "kind": row["kind"],
            "label": _label(row["kind"], row["title"], True),
            "status": row["status"],
            "position": position,
            "ahead": position - 1,
        }
        if row["item_id"] is not None:
            entry["item_id"] = str(row["item_id"])
        yours.append(entry)
    return {"depth": len(rows), "yours": yours}
