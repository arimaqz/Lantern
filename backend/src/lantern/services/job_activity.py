"""Owner-visible job activity for the Jobs page and active-work indicators."""

from __future__ import annotations

from datetime import timedelta
from uuid import UUID

import sqlalchemy as sa
from fastapi import HTTPException
from sqlalchemy.dialects.postgresql import insert as pg_insert

from lantern.db import engine
from lantern.db.schema import items, job_dismissals, jobs, now, sources
from lantern.jobs.worker import AI_KINDS
from lantern.services.ai_queue import _label as ai_label
from lantern.services.reader import record

_OWNER_CANCEL_KINDS = frozenset({"preview", *AI_KINDS})

_KIND_LABELS = {
    "ingest": "Source refresh",
    "preview": "Source preview",
    "summary": "Report summary",
    "daily_summary": "Today's summary",
    "relationships": "Story grouping",
    "briefing": "Scheduled briefing",
    "cve_sync": "CVE catalog sync",
    "kev_sync": "KEV catalog sync",
    "cve_mention_backfill": "CVE mention backfill",
    "watchlist_match": "Watchlist matching",
    "x_credentials": "X credential check",
    "social_stack": "Social stack sync",
}


def _job_label(kind: str, source_name: str | None, item_title: str | None) -> str:
    if kind in AI_KINDS:
        return ai_label(kind, item_title, True)
    base = _KIND_LABELS.get(kind, kind.replace("_", " ").title())
    if kind == "ingest" and source_name:
        short = " ".join(source_name.split())
        if len(short) > 60:
            short = short[:59].rstrip() + "…"
        return f"{base}: {short}"
    return base


def _row_payload(row) -> dict:
    kind = row["kind"]
    cancellable = kind in _OWNER_CANCEL_KINDS and row["status"] in {"queued", "running"}
    return {
        "id": str(row["id"]),
        "kind": kind,
        "status": row["status"],
        "label": _job_label(kind, row.get("source_name"), row.get("item_title")),
        "run_after": row["run_after"].isoformat().replace("+00:00", "Z"),
        "finished_at": (
            row["finished_at"].isoformat().replace("+00:00", "Z") if row["finished_at"] else None
        ),
        "safe_error_code": row["safe_error_code"],
        "cancellable": cancellable,
        "source_id": str(row["source_id"]) if row.get("source_id") else None,
        "item_id": str(row["item_id"]) if row.get("item_id") else None,
        "dismissible": row["status"] in {"succeeded", "failed", "cancelled"},
    }


def _job_select():
    return (
        sa.select(
            jobs.c.id,
            jobs.c.kind,
            jobs.c.status,
            jobs.c.run_after,
            jobs.c.finished_at,
            jobs.c.safe_error_code,
            jobs.c.source_id,
            jobs.c.item_id,
            sources.c.name.label("source_name"),
            items.c.title.label("item_title"),
        )
        .outerjoin(sources, sources.c.id == jobs.c.source_id)
        .outerjoin(items, items.c.id == jobs.c.item_id)
    )


def _active_scope(user_id: UUID, *, include_ingest: bool):
    scope = jobs.c.owner_id == user_id
    if include_ingest:
        scope = sa.or_(scope, sa.and_(jobs.c.owner_id.is_(None), jobs.c.kind == "ingest"))
    return scope


def _dismissed_job_ids(db, user_id: UUID) -> sa.Subquery:
    return sa.select(job_dismissals.c.job_id).where(job_dismissals.c.user_id == user_id).subquery()


def _owned_terminal_job(db, user_id: UUID, job_id: UUID) -> dict | None:
    row = (
        db.execute(
            sa.select(jobs).where(
                jobs.c.id == job_id,
                jobs.c.owner_id == user_id,
                jobs.c.status.in_(["succeeded", "failed", "cancelled"]),
                jobs.c.finished_at.is_not(None),
            )
        )
        .mappings()
        .first()
    )
    return dict(row) if row else None


def dismiss(user_id: UUID, job_id: UUID) -> dict:
    with engine().begin() as db:
        if not _owned_terminal_job(db, user_id, job_id):
            raise HTTPException(404, "job_not_found")
        db.execute(
            pg_insert(job_dismissals)
            .values(user_id=user_id, job_id=job_id, dismissed_at=now())
            .on_conflict_do_nothing()
        )
        record(db, user_id, "job.dismiss", job_id)
    return {"dismissed": str(job_id)}


def dismiss_recent(user_id: UUID) -> dict:
    cutoff = now() - timedelta(hours=24)
    with engine().begin() as db:
        rows = (
            db.execute(
                sa.select(jobs.c.id)
                .where(
                    jobs.c.owner_id == user_id,
                    jobs.c.status.in_(["succeeded", "failed", "cancelled"]),
                    jobs.c.finished_at.is_not(None),
                    jobs.c.finished_at >= cutoff,
                    jobs.c.id.not_in(
                        sa.select(job_dismissals.c.job_id).where(
                            job_dismissals.c.user_id == user_id
                        )
                    ),
                )
                .limit(100)
            )
            .scalars()
            .all()
        )
        if rows:
            db.execute(
                pg_insert(job_dismissals),
                [{"user_id": user_id, "job_id": row, "dismissed_at": now()} for row in rows],
            )
            record(db, user_id, "job.dismiss_all", user_id)
    return {"dismissed_count": len(rows)}


def list_for_user(
    user_id: UUID, *, active_only: bool = True, limit: int = 50, include_ingest: bool = False
) -> dict:
    if limit < 1 or limit > 100:
        limit = 50
    recent_limit = min(limit, 40)
    cutoff = now() - timedelta(hours=24)
    with engine().connect() as db:
        dismissed = _dismissed_job_ids(db, user_id)
        active_rows = (
            db.execute(
                _job_select()
                .where(
                    _active_scope(user_id, include_ingest=include_ingest),
                    jobs.c.status.in_(["queued", "running"]),
                )
                .order_by(
                    sa.case((jobs.c.status == "running", 0), else_=1),
                    jobs.c.run_after,
                    jobs.c.id,
                )
                .limit(limit)
            )
            .mappings()
            .all()
        )
        recent_rows: list = []
        if not active_only:
            recent_rows = list(
                db.execute(
                    _job_select()
                    .where(
                        jobs.c.owner_id == user_id,
                        jobs.c.status.in_(["succeeded", "failed", "cancelled"]),
                        jobs.c.finished_at.is_not(None),
                        jobs.c.finished_at >= cutoff,
                        jobs.c.id.not_in(sa.select(dismissed.c.job_id)),
                    )
                    .order_by(jobs.c.finished_at.desc(), jobs.c.id.desc())
                    .limit(recent_limit)
                )
                .mappings()
                .all()
            )
    active = [_row_payload(row) for row in active_rows]
    recent = [_row_payload(row) for row in recent_rows]
    return {"active": active, "recent": recent if not active_only else []}
