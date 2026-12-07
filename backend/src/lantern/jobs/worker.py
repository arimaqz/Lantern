import argparse
import http.client
import logging
import os
import random
import ssl
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from pathlib import Path
from urllib.parse import urlsplit

import httpx
import sqlalchemy as sa
from pydantic import ValidationError
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import SQLAlchemyError

from lantern.ai.prompts import version_for
from lantern.ai.providers import generate
from lantern.db import engine
from lantern.db.schema import (
    app_settings,
    entries,
    items,
    jobs,
    now,
    previews,
    revisions,
    runs,
    sources,
    summaries,
)
from lantern.domain.content import PolicyError, fingerprint
from lantern.domain.cve_intelligence import is_registry_feed_url
from lantern.domain.retry_after import UpstreamLimit, parse_retry_after
from lantern.ingestion.fetch import Response, fetch
from lantern.ingestion.social import fetch_source, parse_source
from lantern.jobs.cancellation import should_abort_job
from lantern.jobs.cve_sync import process_mention_backfill, process_sync, queue_cve_sync
from lantern.jobs.digests import generate_digest, queue_due
from lantern.jobs.kev_sync import process_kev_sync, queue_kev_sync
from lantern.jobs.watchlist_match import process_watchlist_match, queue_watchlist_match
from lantern.services import stories
from lantern.services.ai_config import selection
from lantern.services.cve_mentions import sync_item_mentions
from lantern.services.maintenance_fence import is_active
from lantern.services.source_verify import probe
from lantern.services.user_prompts import effective


def _maintenance_paused() -> bool:
    with engine().connect() as db:
        return is_active(db)


def schedule() -> int:
    if _maintenance_paused():
        return 0
    count = 0
    with engine().begin() as db:
        due = (
            db.execute(
                sa.select(sources)
                .where(
                    sources.c.enabled.is_(True),
                    sources.c.health != "auth_required",
                    sources.c.archived.is_(False),
                    sources.c.adapter_type != "nvd",
                    sources.c.next_due_at <= now(),
                )
                .with_for_update(skip_locked=True)
            )
            .mappings()
            .all()
        )
        due_ids = [source["id"] for source in due]
        active_ids = set(
            db.scalars(
                sa.select(jobs.c.source_id).where(
                    jobs.c.source_id.in_(due_ids),
                    jobs.c.kind == "ingest",
                    jobs.c.status.in_(["queued", "running"]),
                )
            )
        )
        for source in due:
            if source["id"] not in active_ids:
                db.execute(
                    jobs.insert().values(
                        kind="ingest",
                        source_id=source["id"],
                        run_after=now(),
                        idempotency_key=f"{source['id']}:{source['next_due_at'].isoformat()}",
                    )
                )
                count += 1
            db.execute(
                sources.update()
                .where(sources.c.id == source["id"])
                .values(
                    next_due_at=now()
                    + timedelta(seconds=source["interval_seconds"] * random.uniform(1, 1.2))
                )
            )
    return count


# One local model serves these. A later request waits until the running one finishes.
AI_KINDS = ("summary", "daily_summary", "relationships")
AUTOMATIC_AI_BACKLOG = 100


def _automatic_classification():
    return sa.and_(jobs.c.kind == "relationships", jobs.c.idempotency_key.startswith("relations:"))


def _release_expired(db, kinds) -> None:
    db.execute(
        jobs.update()
        .where(
            jobs.c.kind.in_(kinds),
            jobs.c.status == "running",
            jobs.c.lease_expires_at <= now(),
        )
        .values(
            status=sa.case((jobs.c.attempt_count >= 5, "failed"), else_="queued"),
            fence=jobs.c.fence + 1,
            safe_error_code="lease_expired",
            finished_at=sa.case((jobs.c.attempt_count >= 5, now()), else_=None),
            lease_expires_at=None,
        )
    )


def _ai_running(db) -> bool:
    return bool(
        db.scalar(
            sa.select(sa.func.count())
            .select_from(jobs)
            .where(
                jobs.c.kind.in_(AI_KINDS),
                jobs.c.status == "running",
                jobs.c.lease_expires_at > now(),
            )
        )
    )


def _take(db, kinds) -> dict | None:
    job = (
        db.execute(
            sa.select(jobs)
            .where(
                jobs.c.kind.in_(kinds),
                jobs.c.status == "queued",
                jobs.c.run_after <= now(),
            )
            .order_by(
                sa.case((_automatic_classification(), 1), else_=0),
                jobs.c.run_after,
                jobs.c.id,
            )
            .limit(1)
            .with_for_update(skip_locked=True)
        )
        .mappings()
        .first()
    )
    if not job:
        return None
    return dict(
        db.execute(
            jobs.update()
            .where(jobs.c.id == job["id"])
            .values(
                status="running",
                attempt_count=jobs.c.attempt_count + 1,
                fence=jobs.c.fence + 1,
                lease_expires_at=now() + timedelta(seconds=180),
            )
            .returning(jobs)
        )
        .mappings()
        .one()
    )


def claim(kind: str) -> dict | None:
    with engine().begin() as db:
        if kind in AI_KINDS and not db.scalar(
            sa.text("SELECT pg_try_advisory_xact_lock(450731129)")
        ):
            return None
        # Expired workers lose their fencing token before a replacement starts.
        _release_expired(db, (kind,))
        if kind in AI_KINDS and _ai_running(db):
            return None
        return _take(db, (kind,))


def claim_ai() -> dict | None:
    with engine().begin() as db:
        if not db.scalar(sa.text("SELECT pg_try_advisory_xact_lock(450731129)")):
            return None
        _release_expired(db, AI_KINDS)
        if _ai_running(db):
            return None
        return _take(db, AI_KINDS)


def lock_job(db, job: dict) -> bool:
    if is_active(db):
        return False
    return bool(
        db.scalar(
            sa.select(jobs.c.id)
            .where(
                jobs.c.id == job["id"],
                jobs.c.status == "running",
                jobs.c.fence == job["fence"],
                jobs.c.lease_expires_at > now(),
            )
            .with_for_update()
        )
    )


def commit_ingest(
    job: dict,
    response: Response | None,
    adapter_type: str = "rss",
    *,
    normalized: list | None = None,
    etag_override: str | None = None,
) -> None:
    if normalized is None:
        if response is None or response.status not in {200, 304}:
            status = response.status if response else 0
            raise PolicyError(f"upstream_{status}")
        normalized = parse_source(response.body, adapter_type) if response.status == 200 else []
    elif response is not None and response.status not in {200, 304}:
        raise PolicyError(f"upstream_{response.status}")
    with engine().begin() as db:
        # Source lock precedes job lock everywhere, including pause and manual refresh.
        source = (
            db.execute(sa.select(sources).where(sources.c.id == job["source_id"]).with_for_update())
            .mappings()
            .one()
        )
        if not source["enabled"] or source["archived"] or not lock_job(db, job):
            return
        inserted_count = 0
        story_config = db.scalar(
            sa.select(app_settings.c.value).where(app_settings.c.key == "story_ai")
        )
        remaining_classifications = max(
            0,
            AUTOMATIC_AI_BACKLOG
            - (
                db.scalar(
                    sa.select(sa.func.count())
                    .select_from(jobs)
                    .where(jobs.c.status.in_(["queued", "running"]), _automatic_classification())
                )
                or 0
            ),
        )
        from lantern.domain.youtube import canonical_watch_url

        for entry in normalized:
            entry_url = canonical_watch_url(entry.url)
            update_display = True
            previous = (
                db.execute(
                    sa.select(entries).where(
                        entries.c.source_id == source["id"], entries.c.external_key == entry.key
                    )
                )
                .mappings()
                .first()
            )
            if previous and previous["original_url"] != entry_url:
                raise PolicyError("upstream_id_reused")
            content_hash = fingerprint(entry.title, entry.text)
            identity = db.scalar(
                insert(items)
                .values(
                    canonical_url=entry_url,
                    title=entry.title,
                    text=entry.text,
                    content_hash=content_hash,
                    published_at=entry.published,
                    first_seen_at=now(),
                    last_seen_at=now(),
                )
                .on_conflict_do_nothing()
                .returning(items.c.id)
            )
            if identity:
                inserted_count += 1
            else:
                identity = db.scalar(
                    sa.select(items.c.id).where(items.c.canonical_url == entry_url)
                )
                db.execute(sa.select(items.c.id).where(items.c.id == identity).with_for_update())
                article_host = urlsplit(entry_url).hostname
                observed_urls = db.scalars(
                    sa.select(sources.c.url)
                    .join(entries, entries.c.source_id == sources.c.id)
                    .where(entries.c.item_id == identity)
                    .distinct()
                )
                # Prefer a feed from the publisher, then sort by normalized feed URL.
                candidates = [source["url"], *observed_urls]
                preferred_url = min(
                    candidates, key=lambda url: (urlsplit(url).hostname != article_host, url)
                )
                update_display = source["url"] == preferred_url
                if update_display:
                    db.execute(
                        items.update()
                        .where(items.c.id == identity)
                        .values(
                            title=entry.title,
                            text=entry.text,
                            content_hash=content_hash,
                            published_at=sa.func.coalesce(items.c.published_at, entry.published),
                            last_seen_at=now(),
                        )
                    )
                else:
                    db.execute(
                        items.update().where(items.c.id == identity).values(last_seen_at=now())
                    )
            if (
                update_display
                and source.get("cve_mentions", True)
                and not is_registry_feed_url(source["url"])
            ):
                sync_item_mentions(db, identity, entry.title, entry.text)
            db.execute(
                insert(entries)
                .values(
                    source_id=source["id"],
                    item_id=identity,
                    external_key=entry.key,
                    original_url=entry_url,
                )
                .on_conflict_do_nothing()
            )
            db.execute(
                insert(revisions)
                .values(
                    item_id=identity,
                    content_hash=content_hash,
                    title=entry.title,
                    text=entry.text,
                    observed_at=now(),
                )
                .on_conflict_do_nothing()
            )
            if (
                update_display
                and remaining_classifications
                and story_config
                and story_config.get("automatic")
                and story_config.get("owner_id")
            ):
                inserted_job = db.scalar(
                    insert(jobs)
                    .values(
                        kind="relationships",
                        item_id=identity,
                        owner_id=story_config["owner_id"],
                        run_after=now(),
                        idempotency_key=f"relations:{story_config['owner_id']}:{identity}:{content_hash}",
                    )
                    .on_conflict_do_nothing()
                    .returning(jobs.c.id)
                )
                if inserted_job:
                    remaining_classifications -= 1
        values = {
            "health": "healthy",
            "last_success_at": now(),
            "last_attempt_at": now(),
            "failure_count": 0,
            "safe_error_code": None,
        }
        if etag_override is not None:
            values["etag"] = etag_override
        elif response is not None and response.status == 200:
            values.update(
                etag=response.headers.get("etag"),
                last_modified=response.headers.get("last-modified"),
            )
        if inserted_count:
            values["last_new_item_at"] = now()
        db.execute(sources.update().where(sources.c.id == source["id"]).values(**values))
        db.execute(
            runs.insert().values(
                source_id=source["id"],
                job_id=job["id"],
                finished_at=now(),
                outcome="success",
                inserted=inserted_count,
            )
        )
        db.execute(
            jobs.update()
            .where(jobs.c.id == job["id"])
            .values(status="succeeded", finished_at=now(), result={"inserted": inserted_count})
        )


def commit_verify(job: dict, count: int, meta: dict) -> None:
    with engine().begin() as db:
        source = (
            db.execute(sa.select(sources).where(sources.c.id == job["source_id"]).with_for_update())
            .mappings()
            .one()
        )
        if not lock_job(db, job):
            return
        db.execute(
            sources.update()
            .where(sources.c.id == source["id"])
            .values(
                health="healthy",
                last_attempt_at=now(),
                last_success_at=now(),
                safe_error_code=None,
                failure_count=0,
            )
        )
        db.execute(
            runs.insert().values(
                source_id=source["id"],
                job_id=job["id"],
                finished_at=now(),
                outcome="success",
                inserted=0,
            )
        )
        db.execute(
            jobs.update()
            .where(jobs.c.id == job["id"])
            .values(
                status="succeeded",
                finished_at=now(),
                result={"verified": True, "sample_count": count, **meta},
            )
        )


def _transport_error_code(job: dict) -> str:
    """Direct RSS failures are the publisher feed; social failures are the local gateway."""
    source_id = job.get("source_id")
    if not source_id:
        return "dependency_unavailable"
    with engine().connect() as db:
        adapter = db.scalar(sa.select(sources.c.adapter_type).where(sources.c.id == source_id))
    if adapter in {"rss", "youtube"}:
        return "upstream_unreachable"
    return "dependency_unavailable"


def _verify_health(code: str, adapter_type: str) -> str:
    if code == "upstream_403" and adapter_type in {"rss", "youtube"}:
        return "unavailable"
    if code in {"upstream_401", "upstream_403", "x_auth_required", "rsshub_key_rejected"}:
        return "auth_required"
    if code == "upstream_429":
        return "rate_limited"
    if code in {
        "rsshub_setup_required",
        "invalid_rsshub_endpoint",
        "rsshub_unreachable",
    }:
        return "unverified"
    if code in {
        "telegram_channel_inaccessible",
        "telegram_channel_not_found",
        "social_profile_not_found",
        "social_profile_suspended",
        "social_profile_blocked",
        "rsshub_upstream_unavailable",
    }:
        return "unavailable"
    return "unavailable"


def fail_verify(job: dict, code: str, delay: int = 0) -> None:
    with engine().begin() as db:
        db.execute(
            sa.select(sources.c.id).where(sources.c.id == job["source_id"]).with_for_update()
        )
        if not lock_job(db, job):
            return
        adapter = db.scalar(
            sa.select(sources.c.adapter_type).where(sources.c.id == job["source_id"])
        )
        health = _verify_health(code, adapter or "rss")
        source_values: dict = {
            "health": health,
            "last_attempt_at": now(),
            "safe_error_code": code,
            "failure_count": sources.c.failure_count + 1,
        }
        if code == "upstream_429" and delay > 0:
            source_values["health"] = "rate_limited"
            source_values["next_due_at"] = now() + timedelta(seconds=min(86400, delay))
        db.execute(sources.update().where(sources.c.id == job["source_id"]).values(**source_values))
        db.execute(
            runs.insert().values(
                source_id=job["source_id"],
                job_id=job["id"],
                finished_at=now(),
                outcome="failure",
                inserted=0,
                safe_error_code=code,
            )
        )
        db.execute(
            jobs.update()
            .where(jobs.c.id == job["id"])
            .values(
                status="failed",
                finished_at=now(),
                safe_error_code=code,
                result={"verified": False},
            )
        )


def _ingest_health(code: str, adapter_type: str) -> str:
    if code == "upstream_403" and adapter_type in {"rss", "youtube"}:
        return "unavailable"
    if code in {"upstream_401", "upstream_403", "x_auth_required", "rsshub_key_rejected"}:
        return "auth_required"
    if code == "upstream_429":
        return "rate_limited"
    return "unavailable"


def fail(job: dict, code: str, delay: int = 0) -> None:
    terminal_codes = {
        "upstream_401",
        "upstream_403",
        "invalid_xml",
        "upstream_id_reused",
        "ai_disabled",
        "insufficient_content",
        "x_auth_required",
        "rsshub_setup_required",
        "rsshub_key_rejected",
        "social_original_url_required",
        "ai_request_rejected_check_model",
        "ai_auth_required",
        "ai_output_truncated",
        "ai_empty_response",
        "invalid_provider_response",
        "no_items_today",
        "invalid_briefing_citation",
        "missing_original_url",
    }
    with engine().begin() as db:
        if job["source_id"]:
            db.execute(
                sa.select(sources.c.id).where(sources.c.id == job["source_id"]).with_for_update()
            )
        if not lock_job(db, job):
            return
        adapter = ""
        if job["source_id"]:
            adapter = (
                db.scalar(sa.select(sources.c.adapter_type).where(sources.c.id == job["source_id"]))
                or ""
            )
        # Public RSS 403 is usually a bot wall and must stay retryable.
        terminal = code in terminal_codes and not (code == "upstream_403" and adapter == "rss")
        terminal = terminal or job["attempt_count"] >= 5
        wait = max(delay, min(1800, 30 * 2 ** job["attempt_count"]) + random.randint(0, 10))
        db.execute(
            jobs.update()
            .where(jobs.c.id == job["id"])
            .values(
                status="failed" if terminal else "queued",
                safe_error_code=code,
                run_after=now() + timedelta(seconds=wait),
                finished_at=now() if terminal else None,
                lease_expires_at=None,
            )
        )
        if job["source_id"]:
            health = _ingest_health(code, adapter or "rss")
            db.execute(
                sources.update()
                .where(sources.c.id == job["source_id"])
                .values(
                    health=health,
                    last_attempt_at=now(),
                    safe_error_code=code,
                    failure_count=sources.c.failure_count + 1,
                    next_due_at=now() + timedelta(seconds=max(wait, 1800 if terminal else wait)),
                )
            )
            db.execute(
                runs.insert().values(
                    source_id=job["source_id"],
                    job_id=job["id"],
                    finished_at=now(),
                    outcome="failure",
                    inserted=0,
                    safe_error_code=code,
                )
            )


def summarize(job: dict) -> None:
    with engine().connect() as db:
        item = dict(
            db.execute(sa.select(items).where(items.c.id == job["item_id"])).mappings().one()
        )
        revision = db.scalar(
            sa.select(revisions.c.id).where(
                revisions.c.item_id == item["id"], revisions.c.content_hash == item["content_hash"]
            )
        )
        if not db.scalar(sa.select(entries.c.id).where(entries.c.item_id == item["id"])):
            raise PolicyError("missing_original_url")
    selected = selection()
    prompt = effective(job["owner_id"], "summary")
    body = generate(
        item["title"],
        item["text"],
        selected["provider"],
        selected["model"],
        system_prompt=prompt,
        cancel_check=lambda: should_abort_job(job),
    )
    with engine().begin() as db:
        if not lock_job(db, job):
            return
        db.execute(
            insert(summaries)
            .values(
                item_id=item["id"],
                revision_id=revision,
                input_hash=item["content_hash"],
                provider=selected["provider"],
                model_id=selected["model"],
                prompt_version=version_for("summary", prompt),
                body={
                    **body,
                    "partial": len(item["text"]) > 16000 or len(item["title"]) > 500,
                },
                generated_at=now(),
            )
            .on_conflict_do_nothing()
        )
        db.execute(
            jobs.update()
            .where(jobs.c.id == job["id"])
            .values(status="succeeded", finished_at=now())
        )


def run_ai_once(fetcher=fetch) -> bool:
    if _maintenance_paused():
        return False
    job = claim_ai()
    if not job:
        return False
    return run_once(job["kind"], fetcher, job)


def run_once(kind: str = "ingest", fetcher=fetch, claimed: dict | None = None) -> bool:
    if _maintenance_paused():
        return False
    job = claimed if claimed is not None else claim(kind)
    if not job:
        return False
    kind = job["kind"]
    delay = 0
    try:
        if kind == "relationships":
            stories.process(job, lock_job)
        elif kind == "daily_summary":
            from lantern.services.daily import process

            process(job, lock_job)
        elif kind == "briefing":
            generate_digest(job, lock_job)
        elif kind == "cve_sync":
            process_sync(job, lock_job)
        elif kind == "kev_sync":
            process_kev_sync(job, lock_job)
        elif kind == "watchlist_match":
            process_watchlist_match(job, lock_job)
        elif kind == "cve_mention_backfill":
            process_mention_backfill(job, lock_job)
        elif kind == "preview":
            with engine().connect() as db:
                preview = (
                    db.execute(sa.select(previews).where(previews.c.id == job["preview_id"]))
                    .mappings()
                    .one()
                )
            response = fetch_source(preview["adapter_type"], preview["url"], fetcher=fetcher)
            if response.status != 200:
                raise PolicyError(f"upstream_{response.status}")
            normalized = parse_source(response.body, preview["adapter_type"])
            channel_title = None
            if preview["adapter_type"] == "youtube":
                from lantern.ingestion.youtube import feed_title

                channel_title = feed_title(response.body)
            with engine().begin() as db:
                if lock_job(db, job):
                    result_payload: dict = {
                        "count": len(normalized),
                        "items": [
                            {"title": e.title, "original_url": e.url} for e in normalized[:5]
                        ],
                    }
                    if channel_title:
                        result_payload["channel_title"] = channel_title
                    db.execute(
                        jobs.update()
                        .where(jobs.c.id == job["id"])
                        .values(
                            status="succeeded",
                            finished_at=now(),
                            result=result_payload,
                        )
                    )
        elif kind == "summary":
            summarize(job)
        elif kind == "verify":
            with engine().connect() as db:
                source = dict(
                    db.execute(sa.select(sources).where(sources.c.id == job["source_id"]))
                    .mappings()
                    .one()
                )
            count, meta = probe(
                source["adapter_type"],
                source["url"],
                source["etag"],
                source["last_modified"],
                fetcher,
            )
            commit_verify(job, count, meta)
        else:
            with engine().connect() as db:
                source = dict(
                    db.execute(sa.select(sources).where(sources.c.id == job["source_id"]))
                    .mappings()
                    .one()
                )
            response = fetch_source(
                source["adapter_type"],
                source["url"],
                source["etag"],
                source["last_modified"],
                fetcher,
            )
            if response.status == 429:
                retry_header = response.headers.get("retry-after") or response.headers.get(
                    "Retry-After"
                )
                delay = parse_retry_after(retry_header)
            commit_ingest(job, response, source["adapter_type"])
    except PolicyError as exc:
        if isinstance(exc, UpstreamLimit):
            delay = exc.retry_after
        if kind == "verify":
            fail_verify(job, str(exc), delay)
        else:
            fail(job, str(exc), delay)
    except httpx.TimeoutException:
        code = (
            "ai_timeout"
            if kind in {"summary", "daily_summary", "relationships"}
            else "dependency_timeout"
        )
        if kind == "verify":
            fail_verify(job, code)
        else:
            fail(job, code)
    except ssl.SSLError:
        if kind == "verify":
            fail_verify(job, "tls_verification_failed")
        else:
            fail(job, "tls_verification_failed")
    except http.client.HTTPException:
        if kind == "verify":
            fail_verify(job, "upstream_malformed_response")
        else:
            fail(job, "upstream_malformed_response")
    except (OSError, TimeoutError, httpx.HTTPError):
        code = _transport_error_code(job)
        if kind == "verify":
            fail_verify(job, code)
        else:
            fail(job, code)
    except (ValidationError, ValueError, KeyError, IndexError, TypeError):
        if kind == "verify":
            fail_verify(job, "invalid_provider_response")
        else:
            fail(job, "invalid_provider_response")
    except SQLAlchemyError:
        logging.exception("job_database_error", extra={"job_kind": kind})
        if kind == "verify":
            fail_verify(job, "dependency_unavailable")
        else:
            fail(job, "dependency_unavailable")
    except Exception:
        logging.exception("job_unexpected_error", extra={"job_kind": kind})
        if kind == "verify":
            fail_verify(job, "unexpected_worker_error")
        else:
            fail(job, "unexpected_worker_error")
    return True


# Probes are network-bound. A small pool overlaps them without opening one thread per source.
VERIFY_PARALLEL = 8


def run_verify_batch(fetcher=fetch, workers: int = VERIFY_PARALLEL) -> int:
    if _maintenance_paused():
        return 0
    with engine().connect() as db:
        waiting = (
            db.scalar(
                sa.select(sa.func.count())
                .select_from(jobs)
                .where(
                    jobs.c.kind == "verify",
                    jobs.c.status == "queued",
                    jobs.c.run_after <= now(),
                )
            )
            or 0
        )
    if not waiting:
        return 0
    width = max(1, min(int(workers), VERIFY_PARALLEL, int(waiting)))
    with ThreadPoolExecutor(max_workers=width) as pool:
        finished = list(pool.map(lambda _index: run_once("verify", fetcher), range(width)))
    return sum(1 for done in finished if done)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "mode",
        choices=["scheduler", "ingest", "poll", "source-checks", "briefing", "catalog", "summary"],
    )
    parser.add_argument("--once", action="store_true")
    args = parser.parse_args()
    pause = 1
    while True:
        try:
            if args.mode == "scheduler":
                schedule()
                queue_due()
                queue_cve_sync()
                queue_kev_sync()
                queue_watchlist_match()
            elif args.mode == "summary":
                run_ai_once()
            else:
                if args.mode in {"poll", "ingest"}:
                    run_once("ingest")
                if args.mode in {"source-checks", "ingest"}:
                    run_once("preview")
                    run_verify_batch()
                if args.mode in {"briefing", "ingest"}:
                    run_once("briefing")
                if args.mode in {"catalog", "ingest"}:
                    run_once("cve_sync")
                    run_once("kev_sync")
                    run_once("watchlist_match")
                    run_once("cve_mention_backfill")
            if not args.once and os.name != "nt":
                Path("/tmp/lantern-worker.heartbeat").touch()
            pause = 1
        except SQLAlchemyError:
            logging.exception("worker_database_unavailable")
            pause = min(300, pause * 2)
        except Exception:
            logging.exception("worker_loop_unexpected")
            pause = min(60, pause * 2)
        if args.once:
            return
        time.sleep(pause if pause > 1 else (5 if args.mode == "scheduler" else 1))


if __name__ == "__main__":
    main()
