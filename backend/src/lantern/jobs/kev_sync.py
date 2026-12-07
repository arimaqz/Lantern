"""CISA Known Exploited Vulnerabilities catalog sync job."""

from __future__ import annotations

import json
import random
from datetime import timedelta

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import insert

from lantern.db import engine
from lantern.db.schema import app_settings, cisa_kev, jobs, now
from lantern.domain.content import PolicyError
from lantern.domain.kev import parse_kev_snapshot, snapshot_is_newer
from lantern.domain.retry_after import MAX_RETRY_AFTER_SECONDS, UpstreamLimit
from lantern.ingestion.kev import fetch_catalog
from lantern.services.cve_catalog import touch_kev_catalog

CHECKPOINT_KEY = "kev_sync"
SYNC_INTERVAL_MINUTES = 60
MAX_ATTEMPTS = 5
TERMINAL_CODES = frozenset(
    {
        "invalid_kev_snapshot",
        "invalid_kev_record",
        "invalid_kev_date",
        "invalid_kev_catalog_version",
        "kev_snapshot_stale",
        "unexpected_empty_kev_catalog",
        "upstream_body_too_large",
    }
)


def _load_checkpoint(db, *, lock: bool = False) -> dict:
    stmt = sa.select(app_settings.c.value).where(app_settings.c.key == CHECKPOINT_KEY)
    if lock:
        stmt = stmt.with_for_update()
    row = db.execute(stmt).scalar_one_or_none()
    return dict(row or {})


def _save_checkpoint(db, value: dict) -> None:
    db.execute(
        insert(app_settings)
        .values(key=CHECKPOINT_KEY, value=value)
        .on_conflict_do_update(index_elements=[app_settings.c.key], set_={"value": value})
    )


def _retry_delay(attempt_count: int) -> int:
    return min(1800, 30 * (2 ** max(0, attempt_count - 1)) + random.randint(0, 10))


def _terminal_error(code: str) -> bool:
    return code in TERMINAL_CODES or code.startswith("invalid_kev")


def _finish_job(
    db, job: dict, *, status: str, code: str | None = None, result: dict | None = None
) -> None:
    db.execute(
        jobs.update()
        .where(jobs.c.id == job["id"])
        .values(
            status=status,
            finished_at=now(),
            safe_error_code=code,
            result=result,
            lease_expires_at=None,
        )
    )


def _requeue_transient(db, job: dict, code: str, *, delay: int = 0) -> None:
    if _terminal_error(code) or job["attempt_count"] >= MAX_ATTEMPTS:
        _finish_job(db, job, status="failed", code=code)
        return
    wait = max(delay, _retry_delay(job["attempt_count"]))
    wait = min(MAX_RETRY_AFTER_SECONDS, wait)
    db.execute(
        jobs.update()
        .where(jobs.c.id == job["id"])
        .values(
            status="queued",
            run_after=now() + timedelta(seconds=wait),
            safe_error_code=code,
            finished_at=None,
            lease_expires_at=None,
        )
    )


def queue_kev_sync() -> int:
    tick = int(now().timestamp()) // (SYNC_INTERVAL_MINUTES * 60)
    key = f"kev_sync:tick:{tick}"
    with engine().begin() as db:
        active = db.scalar(
            sa.select(jobs.c.id).where(
                jobs.c.kind == "kev_sync",
                jobs.c.status.in_(["queued", "running"]),
            )
        )
        if active:
            return 0
        existing = (
            db.execute(
                sa.select(
                    jobs.c.id, jobs.c.status, jobs.c.attempt_count, jobs.c.safe_error_code
                ).where(jobs.c.idempotency_key == key)
            )
            .mappings()
            .first()
        )
        if existing:
            if existing["status"] == "succeeded":
                return 0
            if existing["status"] == "failed":
                code = existing["safe_error_code"] or ""
                if _terminal_error(code) or existing["attempt_count"] >= MAX_ATTEMPTS:
                    return 0
                db.execute(
                    jobs.update()
                    .where(jobs.c.id == existing["id"])
                    .values(
                        status="queued",
                        run_after=now()
                        + timedelta(seconds=_retry_delay(existing["attempt_count"])),
                        finished_at=None,
                    )
                )
                return 1
            return 0
        inserted = db.scalar(
            insert(jobs)
            .values(
                kind="kev_sync",
                run_after=now(),
                idempotency_key=key,
            )
            .on_conflict_do_nothing()
            .returning(jobs.c.id)
        )
        return 1 if inserted else 0


def _kev_row_unchanged(existing, record) -> bool:
    return (
        existing["date_added"] == record.date_added
        and existing["due_date"] == record.due_date
        and existing["required_action"] == record.required_action
        and existing["ransomware_use"] == record.ransomware_use
        and existing["vendor_project"] == record.vendor_project
        and existing["product"] == record.product
        and existing["vulnerability_name"] == record.vulnerability_name
        and existing["short_description"] == record.short_description
        and existing["source_url"] == record.source_url
    )


def _reject_unexpected_empty(db, job: dict, checkpoint: dict) -> None:
    """An empty catalog after a good sync is anomalous, not a successful wipe.

    Rows, catalog version, release time, and validators stay on the last good
    snapshot. Health becomes degraded and record_count matches the rows kept.
    """
    row_count = db.scalar(sa.select(sa.func.count()).select_from(cisa_kev)) or 0
    stamped = now().isoformat()
    checkpoint["record_count"] = int(row_count)
    checkpoint["last_error"] = "unexpected_empty_kev_catalog"
    checkpoint["last_attempt_at"] = stamped
    _save_checkpoint(db, checkpoint)
    touch_kev_catalog(db, health="degraded", error="unexpected_empty_kev_catalog")
    _finish_job(db, job, status="failed", code="unexpected_empty_kev_catalog")


def _publish_snapshot(db, snapshot, *, etag: str | None, modified: str | None) -> int:
    stamped = now()
    ids = [record.cve_id for record in snapshot.records]
    for record in snapshot.records:
        existing = (
            db.execute(sa.select(cisa_kev).where(cisa_kev.c.cve_id == record.cve_id))
            .mappings()
            .first()
        )
        synced_at = stamped
        if existing and _kev_row_unchanged(existing, record):
            synced_at = existing["synced_at"]
        db.execute(
            insert(cisa_kev)
            .values(
                cve_id=record.cve_id,
                date_added=record.date_added,
                due_date=record.due_date,
                required_action=record.required_action,
                ransomware_use=record.ransomware_use,
                vendor_project=record.vendor_project,
                product=record.product,
                vulnerability_name=record.vulnerability_name,
                short_description=record.short_description,
                source_url=record.source_url,
                synced_at=synced_at,
            )
            .on_conflict_do_update(
                index_elements=[cisa_kev.c.cve_id],
                set_={
                    "date_added": record.date_added,
                    "due_date": record.due_date,
                    "required_action": record.required_action,
                    "ransomware_use": record.ransomware_use,
                    "vendor_project": record.vendor_project,
                    "product": record.product,
                    "vulnerability_name": record.vulnerability_name,
                    "short_description": record.short_description,
                    "source_url": record.source_url,
                    "synced_at": synced_at,
                },
            )
        )
    if ids:
        db.execute(sa.delete(cisa_kev).where(cisa_kev.c.cve_id.not_in(ids)))
    checkpoint = {
        "catalog_version": snapshot.catalog_version,
        "date_released": snapshot.date_released.isoformat(),
        "etag": etag,
        "last_modified": modified,
        "record_count": len(ids),
        "last_success_at": stamped.isoformat(),
        "last_error": None,
        "last_attempt_at": stamped.isoformat(),
        "last_not_modified_at": None,
    }
    _save_checkpoint(db, checkpoint)
    touch_kev_catalog(db, health="healthy", success=True)
    return len(ids)


def process_kev_sync(job: dict, lock_job_fn) -> None:
    with engine().connect() as db:
        checkpoint = _load_checkpoint(db)
    etag = checkpoint.get("etag")
    modified = checkpoint.get("last_modified")

    try:
        response = fetch_catalog(etag=etag, modified=modified)
    except PolicyError as exc:
        code = str(exc)
        delay = exc.retry_after if isinstance(exc, UpstreamLimit) else 0
        with engine().begin() as db:
            if lock_job_fn(db, job):
                checkpoint = _load_checkpoint(db)
                checkpoint["last_error"] = code
                checkpoint["last_attempt_at"] = now().isoformat()
                _save_checkpoint(db, checkpoint)
                touch_kev_catalog(db, health="unavailable", error=code)
                _requeue_transient(db, job, code, delay=delay)
        return

    if response.status == 304:
        stamped = now().isoformat()
        with engine().begin() as db:
            if not lock_job_fn(db, job):
                return
            checkpoint = _load_checkpoint(db)
            checkpoint.update(
                {
                    "last_attempt_at": stamped,
                    "last_not_modified_at": stamped,
                    "last_error": None,
                }
            )
            _save_checkpoint(db, checkpoint)
            touch_kev_catalog(db, health="healthy", success=True)
            _finish_job(db, job, status="succeeded", result={"not_modified": True})
        return

    try:
        payload = json.loads(response.body)
        snapshot = parse_kev_snapshot(payload)
    except (json.JSONDecodeError, PolicyError, ValueError) as exc:
        code = str(exc) if isinstance(exc, PolicyError) else "invalid_kev_snapshot"
        with engine().begin() as db:
            if lock_job_fn(db, job):
                checkpoint = _load_checkpoint(db)
                checkpoint["last_error"] = code
                checkpoint["last_attempt_at"] = now().isoformat()
                _save_checkpoint(db, checkpoint)
                touch_kev_catalog(db, health="unavailable", error=code)
                _finish_job(db, job, status="failed", code=code)
        return

    headers = {k.lower(): v for k, v in response.headers.items()}
    new_etag = headers.get("etag")
    new_modified = headers.get("last-modified")
    fetched_version = checkpoint.get("catalog_version")
    fetched_released = checkpoint.get("date_released")

    with engine().begin() as db:
        if not lock_job_fn(db, job):
            return
        live = _load_checkpoint(db, lock=True)
        newer = snapshot_is_newer(
            catalog_version=snapshot.catalog_version,
            date_released=snapshot.date_released,
            previous_version=live.get("catalog_version"),
            previous_released=live.get("date_released"),
        )
        if not newer:
            # A newer publish won the race. Leave its rows and health alone.
            raced = (
                live.get("catalog_version") != fetched_version
                or live.get("date_released") != fetched_released
            )
            if not raced:
                live["last_error"] = "kev_snapshot_stale"
                live["last_attempt_at"] = now().isoformat()
                _save_checkpoint(db, live)
                touch_kev_catalog(db, health="unavailable", error="kev_snapshot_stale")
            _finish_job(db, job, status="failed", code="kev_snapshot_stale")
            return
        if not snapshot.records:
            prior = int(live.get("record_count") or 0)
            existing_rows = db.scalar(sa.select(sa.func.count()).select_from(cisa_kev)) or 0
            if prior > 0 or existing_rows > 0:
                _reject_unexpected_empty(db, job, live)
            else:
                _finish_job(db, job, status="failed", code="invalid_kev_snapshot")
            return
        count = _publish_snapshot(db, snapshot, etag=new_etag, modified=new_modified)
        _finish_job(
            db,
            job,
            status="succeeded",
            result={"upserted": count, "catalog_version": snapshot.catalog_version},
        )
