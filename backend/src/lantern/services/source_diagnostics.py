"""Admin-facing source run history without leaking raw upstream data."""

from __future__ import annotations

import uuid

import sqlalchemy as sa
from fastapi import HTTPException

from lantern.db import engine
from lantern.db.schema import jobs, now, runs, sources

RUN_LIMIT = 25

ACTION_HINTS: dict[str, tuple[str, str]] = {
    "upstream_unreachable": ("Publisher feed could not be reached.", "retry"),
    "dependency_unavailable": ("A required local gateway is unavailable.", "worker"),
    "upstream_401": ("Authentication is required for this integration.", "reconnect"),
    "upstream_403": ("The publisher blocked automated access.", "retry"),
    "x_auth_required": ("X credentials are missing or expired.", "reconnect"),
    "rsshub_setup_required": ("RSSHub needs operator configuration.", "settings"),
    "rsshub_key_rejected": ("RSSHub rejected the configured access key.", "settings"),
    "upstream_429": ("Upstream rate limit; Lantern will retry.", "wait"),
    "invalid_xml": ("The feed response was not valid XML.", "retry"),
}


def _action_for(code: str | None, adapter: str) -> str:
    if not code:
        return "none"
    if code in ACTION_HINTS:
        return ACTION_HINTS[code][1]
    if code.startswith("upstream_"):
        return "retry"
    return "retry"


def _explain(code: str | None, adapter: str) -> str | None:
    if not code:
        return None
    if code in ACTION_HINTS:
        return ACTION_HINTS[code][0]
    return "The last check failed; see source health for the safe error code."


def source_run_history(source_id: uuid.UUID) -> dict:
    with engine().connect() as db:
        source = db.execute(sa.select(sources).where(sources.c.id == source_id)).mappings().first()
        if not source:
            raise HTTPException(404, "not_found")
        running = db.scalar(
            sa.select(jobs.c.id).where(
                jobs.c.source_id == source_id,
                jobs.c.kind.in_(("ingest", "verify")),
                jobs.c.status == "running",
            )
        )
        queued = db.scalar(
            sa.select(jobs.c.id).where(
                jobs.c.source_id == source_id,
                jobs.c.kind.in_(("ingest", "verify")),
                jobs.c.status == "queued",
            )
        )
        pending_retry = db.scalar(
            sa.select(jobs.c.run_after).where(
                jobs.c.source_id == source_id,
                jobs.c.kind == "ingest",
                jobs.c.status == "queued",
                jobs.c.run_after > now(),
            )
        )
        run_rows = [
            dict(r)
            for r in db.execute(
                sa.select(runs)
                .where(runs.c.source_id == source_id)
                .order_by(runs.c.finished_at.desc())
                .limit(RUN_LIMIT)
            ).mappings()
        ]
    never_ran = not source["last_attempt_at"] and not run_rows
    overdue = (
        source["enabled"]
        and not running
        and not queued
        and source["next_due_at"] is not None
        and source["next_due_at"] < now()
        and source["health"] in {"healthy", "unverified"}
    )
    status = "paused"
    if source["enabled"]:
        if running:
            status = "in_progress"
        elif queued and pending_retry and source["health"] not in {"healthy", "unverified"}:
            status = "retry_scheduled"
        elif queued:
            status = "queued"
        elif never_ran:
            status = "never_ran"
        elif overdue:
            status = "overdue"
        elif source["health"] in {"healthy", "unverified"}:
            if source["last_success_at"] and not source["last_new_item_at"]:
                status = "healthy_no_new"
            else:
                status = "healthy"
        else:
            status = "failed"
    runs_out = []
    for row in run_rows:
        runs_out.append(
            {
                "id": str(row["id"]),
                "finished_at": row["finished_at"],
                "outcome": row["outcome"],
                "inserted": row["inserted"],
                "safe_error_code": row["safe_error_code"],
                "explanation": _explain(row["safe_error_code"], source["adapter_type"]),
                "suggested_action": _action_for(row["safe_error_code"], source["adapter_type"]),
            }
        )
    return {
        "source_id": str(source_id),
        "enabled": source["enabled"],
        "health": source["health"],
        "status": status,
        "last_success_at": source["last_success_at"],
        "last_new_item_at": source["last_new_item_at"],
        "next_scheduled_at": source["next_due_at"],
        "next_retry_at": pending_retry,
        "safe_error_code": source["safe_error_code"],
        "current_explanation": _explain(source["safe_error_code"], source["adapter_type"]),
        "suggested_action": _action_for(source["safe_error_code"], source["adapter_type"]),
        "runs": runs_out,
    }
