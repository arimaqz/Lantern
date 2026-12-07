"""Merge source configuration bundles and replace-restore encrypted snapshots."""

import json
import uuid
from uuid import UUID

import sqlalchemy as sa
from fastapi import HTTPException

from lantern.config import settings
from lantern.db import engine, maintenance_engine
from lantern.db.schema import audit, now, sources, users
from lantern.domain.content import PolicyError
from lantern.services.backups import WEB_MAX_BYTES, replace_restore_conn
from lantern.services.exports import SOURCE_CONFIG_KEYS, _size_check
from lantern.services.maintenance_fence import RestoreBusy, restore_lock
from lantern.services.reader import _fence_source_jobs, record
from lantern.services.source_catalog import active_source_by_identity, resolve_source_submission


def import_app_backup(raw: bytes, password: str, actor: UUID, actor_username: str) -> dict:
    if not settings().maintenance_elevated:
        raise HTTPException(
            503,
            "restore_operator_required",
        )
    _size_check(raw)
    try:
        with restore_lock(engine()), maintenance_engine().begin() as db:
            result = replace_restore_conn(db, raw, password, limit=WEB_MAX_BYTES)
            restored_actor = db.scalar(
                sa.select(users.c.id).where(users.c.username == actor_username.lower())
            )
            db.execute(
                audit.insert().values(
                    actor_id=restored_actor,
                    action="import.app",
                    target_id=actor_username if restored_actor is None else "replace",
                    created_at=now(),
                )
            )
    except RestoreBusy:
        raise HTTPException(409, "restore_in_progress") from None
    except ValueError as exc:
        message = str(exc)
        if "existing private Telegram data" in message:
            raise HTTPException(409, "private_data_requires_full_backup") from None
        if "authentication failed" in message:
            raise HTTPException(422, "backup_authentication_failed") from None
        if "schema" in message or "format" in message:
            raise HTTPException(422, "unsupported_backup_format") from None
        if "InsufficientPrivilege" in message or "permission denied" in message.lower():
            raise HTTPException(503, "restore_unavailable") from None
        raise HTTPException(422, "import_failed") from None
    except sa.exc.ProgrammingError as exc:
        if exc.orig and getattr(exc.orig, "sqlstate", "") == "42501":
            raise HTTPException(503, "restore_unavailable") from None
        raise
    return result


def _config_row(row: dict) -> dict:
    if not isinstance(row, dict):
        raise HTTPException(422, "unsupported_import_format")
    missing = [key for key in SOURCE_CONFIG_KEYS if key not in row]
    if missing:
        raise HTTPException(422, "unsupported_import_format")
    name, url, adapter_type, enabled, interval = (row[key] for key in SOURCE_CONFIG_KEYS)
    if (
        not isinstance(name, str)
        or not isinstance(url, str)
        or not isinstance(adapter_type, str)
        or not isinstance(enabled, bool)
        or type(interval) is not int
        or not 300 <= interval <= 604800
    ):
        raise HTTPException(422, "unsupported_import_format")
    return {key: row[key] for key in SOURCE_CONFIG_KEYS}


def import_sources_json(actor: UUID, raw: bytes) -> dict:
    _size_check(raw)
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise HTTPException(422, "invalid_json") from exc
    if not isinstance(payload, dict):
        raise HTTPException(422, "unsupported_import_format")
    if payload.get("format") != 1 or payload.get("kind") != "sources":
        raise HTTPException(422, "unsupported_import_format")
    if payload.get("scope") not in {None, "configuration"}:
        raise HTTPException(422, "unsupported_import_format")

    stats: dict = {"sources_created": 0, "sources_updated": 0, "catalog_sync_skipped": []}
    catalog_sync = payload.get("catalog_sync") or []
    if catalog_sync and not isinstance(catalog_sync, list):
        raise HTTPException(422, "unsupported_import_format")
    source_rows = payload.get("sources", [])
    if not isinstance(source_rows, list):
        raise HTTPException(422, "unsupported_import_format")
    rows = [_config_row(row) for row in source_rows]
    if not rows and catalog_sync:
        skipped: list[str] = []
        for entry in catalog_sync:
            kind = entry.get("kind") if isinstance(entry, dict) else entry
            if kind != "kev":
                raise HTTPException(422, "unsupported_import_format")
            skipped.append("kev")
        stats["catalog_sync_skipped"] = skipped
        stats["catalog_sync_note"] = (
            "CISA KEV catalog sync is built-in metadata and was skipped. No source was created."
        )
        return stats
    if not rows and not catalog_sync:
        raise HTTPException(422, "export_selection_empty")

    with engine().begin() as db:
        active = (
            db.scalar(
                sa.select(sa.func.count()).select_from(sources).where(sources.c.archived.is_(False))
            )
            or 0
        )
        incoming_urls = {row["url"] for row in rows}
        existing_urls = set(
            db.scalars(sa.select(sources.c.url).where(sources.c.url.in_(incoming_urls))).all()
        )
        if active + len(incoming_urls - existing_urls) > 1000:
            raise HTTPException(429, "source_limit")

        for row in rows:
            try:
                adapter_type, url, identity_key = resolve_source_submission(
                    url=row["url"], adapter_type=row["adapter_type"]
                )
            except PolicyError as exc:
                raise HTTPException(422, "invalid_source_url") from exc
            row = {**row, "url": url, "adapter_type": adapter_type}
            existing = (
                db.execute(sa.select(sources).where(sources.c.url == row["url"])).mappings().first()
            )
            enabled = row.get("enabled", True)
            if existing:
                _fence_source_jobs(db, existing["id"])
                db.execute(
                    sources.update()
                    .where(sources.c.id == existing["id"])
                    .values(
                        name=row["name"],
                        adapter_type=row["adapter_type"],
                        identity_key=identity_key,
                        enabled=enabled,
                        archived=False,
                        interval_seconds=row["interval_seconds"],
                        config_version=existing["config_version"] + 1,
                        health="unverified" if enabled else "paused",
                        etag=None,
                        last_modified=None,
                        next_due_at=now() if enabled else existing["next_due_at"],
                        last_attempt_at=None,
                        last_success_at=None,
                        last_new_item_at=None,
                        failure_count=0,
                        safe_error_code=None,
                    )
                )
                stats["sources_updated"] += 1
            else:
                if active_source_by_identity(db, identity_key):
                    raise HTTPException(409, "source_url_conflict")
                db.execute(
                    sources.insert().values(
                        id=uuid.uuid4(),
                        name=row["name"],
                        adapter_type=row["adapter_type"],
                        url=row["url"],
                        identity_key=identity_key,
                        enabled=enabled,
                        archived=False,
                        config_version=1,
                        interval_seconds=row["interval_seconds"],
                        health="unverified" if enabled else "paused",
                        next_due_at=now() if enabled else now(),
                        failure_count=0,
                    )
                )
                stats["sources_created"] += 1

        record(
            db, actor, "import.sources", str(stats["sources_created"] + stats["sources_updated"])
        )
    return stats
