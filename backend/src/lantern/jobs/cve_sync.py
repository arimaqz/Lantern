"""NVD CVE catalog sync and mention backfill jobs."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import insert

from lantern.db import engine
from lantern.db.schema import app_settings, cves, jobs, now, sources
from lantern.domain.content import PolicyError
from lantern.domain.cve import normalize_cve_id, parse_nvd_vulnerability
from lantern.domain.retry_after import MAX_RETRY_AFTER_SECONDS, UpstreamLimit
from lantern.ingestion.nvd import fetch_page
from lantern.services.cve_catalog import nvd_source_row, touch_nvd_source
from lantern.services.cve_mentions import backfill_batch

CHECKPOINT_KEY = "cve_sync"
BACKFILL_KEY = "cve_mention_backfill"
RESULTS_PER_PAGE = 100
PAGE_DELAY = timedelta(seconds=7)
SYNC_INTERVAL = timedelta(minutes=15)
INITIAL_WINDOW = timedelta(days=30)
RECENT_WINDOW = timedelta(days=7)
MOD_OVERLAP = timedelta(hours=1)


def _load_checkpoint(db) -> dict:
    row = db.execute(
        sa.select(app_settings.c.value).where(app_settings.c.key == CHECKPOINT_KEY)
    ).scalar_one_or_none()
    return dict(row or {})


def _save_checkpoint(db, value: dict) -> None:
    db.execute(
        insert(app_settings)
        .values(key=CHECKPOINT_KEY, value=value)
        .on_conflict_do_update(index_elements=[app_settings.c.key], set_={"value": value})
    )


def nvd_timestamp(value: datetime) -> str:
    return value.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.000Z")


def parse_nvd_timestamp(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def watermark_after_window_end(window_end: str) -> str:
    return nvd_timestamp(parse_nvd_timestamp(window_end) - MOD_OVERLAP)


def queue_cve_sync() -> int:
    tick = int(now().timestamp()) // int(SYNC_INTERVAL.total_seconds())
    with engine().begin() as db:
        catalog = nvd_source_row(db)
        if not catalog or not catalog["enabled"]:
            return 0
        source_id = catalog["id"]
        active = db.scalar(
            sa.select(jobs.c.id).where(
                jobs.c.kind == "cve_sync",
                jobs.c.status.in_(["queued", "running"]),
            )
        )
        if active:
            return 0
        inserted = db.scalar(
            insert(jobs)
            .values(
                kind="cve_sync",
                source_id=source_id,
                run_after=now(),
                idempotency_key=f"cve_sync:tick:{tick}",
            )
            .on_conflict_do_nothing()
            .returning(jobs.c.id)
        )
        return 1 if inserted else 0


def _enqueue_followup(db, *, delay: timedelta, suffix: str) -> None:
    catalog = nvd_source_row(db)
    if not catalog or not catalog["enabled"]:
        return
    db.execute(
        insert(jobs)
        .values(
            kind="cve_sync",
            source_id=catalog["id"],
            run_after=now() + delay,
            idempotency_key=f"cve_sync:cont:{suffix}:{now().timestamp()}",
        )
        .on_conflict_do_nothing()
    )


def _maybe_start_backfill(db) -> None:
    flag = db.execute(
        sa.select(app_settings.c.value).where(app_settings.c.key == BACKFILL_KEY)
    ).scalar_one_or_none()
    if flag and flag.get("complete"):
        return
    active = db.scalar(
        sa.select(jobs.c.id).where(
            jobs.c.kind == "cve_mention_backfill",
            jobs.c.status.in_(["queued", "running"]),
        )
    )
    if active:
        return
    db.execute(
        insert(jobs)
        .values(
            kind="cve_mention_backfill",
            run_after=now(),
            idempotency_key="cve_mention_backfill:initial",
        )
        .on_conflict_do_nothing()
    )


def _same_score(left, right) -> bool:
    if left is None or right is None:
        return left is right
    return Decimal(str(left)) == Decimal(str(right))


def _stored_row_stands(existing, record) -> bool:
    """Keep the stored row when it is newer, or when nothing substantive changed.

    synced_at stays put in both cases so watchlists do not treat a replay as a
    new observation.
    """
    if existing["modified_at"] > record.modified_at:
        return True
    return (
        existing["published_at"] == record.published_at
        and existing["modified_at"] == record.modified_at
        and existing["summary"] == record.summary
        and existing["severity"] == record.severity
        and _same_score(existing["cvss_score"], record.cvss_score)
        and existing["cvss_version"] == record.cvss_version
        and existing["nvd_url"] == record.nvd_url
    )


def _upsert_records(db, records) -> int:
    count = 0
    stamped = now()
    for record in records:
        cve_id = normalize_cve_id(record.cve_id)
        existing = db.execute(sa.select(cves).where(cves.c.cve_id == cve_id)).mappings().first()
        if existing and _stored_row_stands(existing, record):
            continue
        db.execute(
            insert(cves)
            .values(
                cve_id=cve_id,
                published_at=record.published_at,
                modified_at=record.modified_at,
                summary=record.summary,
                severity=record.severity,
                cvss_score=record.cvss_score,
                cvss_version=record.cvss_version,
                nvd_url=record.nvd_url,
                synced_at=stamped,
            )
            .on_conflict_do_update(
                index_elements=[cves.c.cve_id],
                set_={
                    "published_at": record.published_at,
                    "modified_at": record.modified_at,
                    "summary": record.summary,
                    "severity": record.severity,
                    "cvss_score": record.cvss_score,
                    "cvss_version": record.cvss_version,
                    "nvd_url": record.nvd_url,
                    "synced_at": stamped,
                },
            )
        )
        count += 1
    return count


def process_sync(job: dict, lock_job_fn) -> None:
    with engine().begin() as db:
        if not lock_job_fn(db, job):
            return
        catalog = nvd_source_row(db)
        if not catalog or not catalog["enabled"]:
            db.execute(
                jobs.update()
                .where(jobs.c.id == job["id"])
                .values(status="cancelled", finished_at=now(), safe_error_code="catalog_paused")
            )
            return
        checkpoint = _load_checkpoint(db)
        moment = now()
        if not checkpoint.get("recent_complete"):
            mode = "recent"
            start_index = int(checkpoint.get("recent_start_index") or 0)
            if not checkpoint.get("recent_pub_start"):
                checkpoint["recent_pub_start"] = nvd_timestamp(moment - RECENT_WINDOW)
                checkpoint["recent_pub_end"] = nvd_timestamp(moment)
                _save_checkpoint(db, checkpoint)
            params = {
                "pubStartDate": checkpoint["recent_pub_start"],
                "pubEndDate": checkpoint["recent_pub_end"],
                "resultsPerPage": RESULTS_PER_PAGE,
                "startIndex": start_index,
            }
        elif not checkpoint.get("initial_complete"):
            mode = "published"
            start_index = int(checkpoint.get("pub_start_index") or 0)
            if not checkpoint.get("pub_window_start"):
                checkpoint["pub_window_start"] = nvd_timestamp(moment - INITIAL_WINDOW)
                checkpoint["pub_window_end"] = nvd_timestamp(moment)
                _save_checkpoint(db, checkpoint)
            params = {
                "pubStartDate": checkpoint["pub_window_start"],
                "pubEndDate": checkpoint["pub_window_end"],
                "resultsPerPage": RESULTS_PER_PAGE,
                "startIndex": start_index,
            }
        else:
            mode = "last_mod"
            start_index = int(checkpoint.get("last_mod_start_index") or 0)
            if not checkpoint.get("last_mod_window_end"):
                checkpoint["last_mod_window_end"] = nvd_timestamp(moment)
                _save_checkpoint(db, checkpoint)
            watermark = checkpoint.get("last_mod_watermark")
            params = {
                "lastModStartDate": watermark or nvd_timestamp(moment - INITIAL_WINDOW),
                "lastModEndDate": checkpoint["last_mod_window_end"],
                "resultsPerPage": RESULTS_PER_PAGE,
                "startIndex": start_index,
            }

    try:
        payload = fetch_page(params)
        vulnerabilities = payload.get("vulnerabilities")
        total = payload.get("totalResults")
        page_index = payload.get("startIndex")
        page_size = payload.get("resultsPerPage")
        if (
            not isinstance(vulnerabilities, list)
            or type(total) is not int
            or total < 0
            or type(page_index) is not int
            or page_index != start_index
            or type(page_size) is not int
            or page_size != RESULTS_PER_PAGE
            or start_index < 0
            or start_index > total
        ):
            raise PolicyError("invalid_nvd_page")
        expected_count = min(RESULTS_PER_PAGE, total - start_index)
        if len(vulnerabilities) != expected_count:
            raise PolicyError("invalid_nvd_page")
        seen: set[str] = set()
        records = []
        for wrapper in vulnerabilities:
            if not isinstance(wrapper, dict):
                raise PolicyError("invalid_nvd_record")
            record = parse_nvd_vulnerability(wrapper)
            if record is None:
                raise PolicyError("invalid_nvd_record")
            if record.cve_id in seen:
                raise PolicyError("invalid_nvd_page")
            seen.add(record.cve_id)
            records.append(record)
    except PolicyError as exc:
        code = str(exc)
        delay = exc.retry_after if isinstance(exc, UpstreamLimit) else 0
        with engine().begin() as db:
            if lock_job_fn(db, job):
                checkpoint = _load_checkpoint(db)
                checkpoint["last_error"] = code
                checkpoint["last_attempt_at"] = now().isoformat()
                _save_checkpoint(db, checkpoint)
                if code == "upstream_429" and job["attempt_count"] < 5:
                    wait = delay or min(1800, 30 * (2 ** max(0, job["attempt_count"] - 1)))
                    wait = min(MAX_RETRY_AFTER_SECONDS, wait)
                    touch_nvd_source(db, health="rate_limited", error=code)
                    catalog = nvd_source_row(db)
                    if catalog:
                        db.execute(
                            sources.update()
                            .where(sources.c.id == catalog["id"])
                            .values(
                                health="rate_limited",
                                next_due_at=now() + timedelta(seconds=wait),
                            )
                        )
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
                    return
                touch_nvd_source(db, health="unavailable", error=code)
                db.execute(
                    jobs.update()
                    .where(jobs.c.id == job["id"])
                    .values(
                        status="failed",
                        finished_at=now(),
                        safe_error_code=code,
                        lease_expires_at=None,
                    )
                )
        return

    next_index = start_index + len(vulnerabilities)

    with engine().begin() as db:
        if not lock_job_fn(db, job):
            return
        upserted = _upsert_records(db, (record for record in records if record is not None))
        checkpoint = _load_checkpoint(db)
        checkpoint.update(
            {
                "mode": mode,
                "last_success_at": now().isoformat(),
                "last_error": None,
                "last_attempt_at": now().isoformat(),
                "total_results": total,
            }
        )
        more_pages = next_index < total
        if more_pages:
            if mode == "recent":
                checkpoint["recent_start_index"] = next_index
            elif mode == "published":
                checkpoint["pub_start_index"] = next_index
            else:
                checkpoint["last_mod_start_index"] = next_index
            _save_checkpoint(db, checkpoint)
            _enqueue_followup(db, delay=PAGE_DELAY, suffix=f"{mode}:{next_index}")
        else:
            if mode == "recent":
                checkpoint["recent_complete"] = True
                checkpoint["recent_start_index"] = 0
                checkpoint.pop("recent_pub_start", None)
                checkpoint.pop("recent_pub_end", None)
                checkpoint["pub_start_index"] = 0
            elif mode == "published":
                pub_end = checkpoint.get("pub_window_end")
                checkpoint["initial_complete"] = True
                checkpoint["pub_start_index"] = 0
                checkpoint.pop("pub_window_start", None)
                checkpoint.pop("pub_window_end", None)
                checkpoint["last_mod_watermark"] = (
                    watermark_after_window_end(pub_end)
                    if pub_end
                    else nvd_timestamp(moment - MOD_OVERLAP)
                )
            else:
                mod_end = checkpoint.get("last_mod_window_end")
                checkpoint["last_mod_watermark"] = (
                    watermark_after_window_end(mod_end)
                    if mod_end
                    else nvd_timestamp(moment - MOD_OVERLAP)
                )
                checkpoint["last_mod_start_index"] = 0
                checkpoint.pop("last_mod_window_end", None)
            _save_checkpoint(db, checkpoint)
            if mode == "recent":
                _enqueue_followup(db, delay=PAGE_DELAY, suffix="after_recent")
            elif mode == "published":
                _maybe_start_backfill(db)
        touch_nvd_source(db, health="healthy", success=True)
        db.execute(
            jobs.update()
            .where(jobs.c.id == job["id"])
            .values(
                status="succeeded",
                finished_at=now(),
                result={"upserted": upserted, "page_count": len(vulnerabilities), "total": total},
            )
        )


def process_mention_backfill(job: dict, lock_job_fn) -> None:
    with engine().begin() as db:
        if not lock_job_fn(db, job):
            return
        state = db.execute(
            sa.select(app_settings.c.value).where(app_settings.c.key == BACKFILL_KEY)
        ).scalar_one_or_none()
        state = dict(state or {})
        after = state.get("after_id")
        if after:
            after = uuid.UUID(after)
        count, last_id = backfill_batch(db, after_id=after, limit=400)
        if last_id:
            state["after_id"] = str(last_id)
            db.execute(
                insert(app_settings)
                .values(key=BACKFILL_KEY, value=state)
                .on_conflict_do_update(index_elements=[app_settings.c.key], set_={"value": state})
            )
            db.execute(
                insert(jobs)
                .values(
                    kind="cve_mention_backfill",
                    run_after=now(),
                    idempotency_key=f"cve_mention_backfill:{last_id}",
                )
                .on_conflict_do_nothing()
            )
            db.execute(
                jobs.update()
                .where(jobs.c.id == job["id"])
                .values(
                    status="succeeded",
                    finished_at=now(),
                    result={"processed": count, "complete": False},
                )
            )
            return
        state["complete"] = True
        db.execute(
            insert(app_settings)
            .values(key=BACKFILL_KEY, value=state)
            .on_conflict_do_update(index_elements=[app_settings.c.key], set_={"value": state})
        )
        db.execute(
            jobs.update()
            .where(jobs.c.id == job["id"])
            .values(
                status="succeeded",
                finished_at=now(),
                result={"processed": count, "complete": True},
            )
        )
