"""Authenticated export bundles; secrets and sessions stay out of partial exports."""

import json
import os
import tempfile
from datetime import datetime
from pathlib import Path
from threading import BoundedSemaphore
from typing import Literal
from uuid import UUID

import sqlalchemy as sa
from fastapi import HTTPException

from lantern.db import engine
from lantern.db.schema import now, sources
from lantern.services.backups import MAX_BYTES, WEB_MAX_BYTES, backup
from lantern.services.reader import record

Group = Literal["rss", "telegram", "x", "youtube", "other"]
SOURCE_CONFIG_KEYS = ("name", "url", "adapter_type", "enabled", "interval_seconds")
_export_slots = BoundedSemaphore(1)


def _group(adapter: str) -> Group:
    return (
        adapter if adapter in {"rss", "telegram", "x", "youtube"} else "other"  # type: ignore[return-value]
    )


def resolve_source_ids(groups: list[Group], source_ids: list[UUID], rows: list[dict]) -> list[UUID]:
    selected: set[UUID] = set(source_ids)
    group_set = set(groups)
    for row in rows:
        if _group(row["adapter_type"]) in group_set:
            selected.add(row["id"])
    return sorted(selected)


def _config_row(row: dict) -> dict:
    return {key: row[key] for key in SOURCE_CONFIG_KEYS}


def _size_check(payload: bytes) -> None:
    if len(payload) > MAX_BYTES:
        raise HTTPException(413, "export_too_large")


def export_app_backup(password: str, actor: UUID) -> tuple[bytes, dict]:
    if not _export_slots.acquire(blocking=False):
        raise HTTPException(409, "export_in_progress")
    try:
        return _export_app_backup(password, actor)
    finally:
        _export_slots.release()


def _export_app_backup(password: str, actor: UUID) -> tuple[bytes, dict]:
    fd, name = tempfile.mkstemp(suffix=".lantern")
    os.close(fd)
    path = Path(name)
    try:
        meta = backup(engine(), path, password, web=True)
        data = path.read_bytes()
        if len(data) > WEB_MAX_BYTES:
            raise HTTPException(413, "export_too_large")
        with engine().begin() as db:
            record(db, actor, "export.app", "full")
        return data, meta
    except ValueError as exc:
        raise HTTPException(422, str(exc).replace(" ", "_")) from None
    finally:
        path.unlink(missing_ok=True)


KEV_CATALOG_EXPORT = {
    "kind": "kev",
    "label": "CISA KEV catalog",
    "url": "https://www.cisa.gov/sites/default/files/feeds/known_exploited_vulnerabilities.json",
}


def export_sources(
    actor: UUID,
    groups: list[Group],
    source_ids: list[UUID],
    *,
    catalog_sync: list[str] | None = None,
) -> tuple[bytes, str, str]:
    with engine().connect() as db:
        rows = [
            dict(r)
            for r in db.execute(sa.select(sources).where(sources.c.archived.is_(False))).mappings()
        ]
    catalog_sync = catalog_sync or []
    chosen = resolve_source_ids(groups, source_ids, rows)
    if not chosen and not catalog_sync:
        raise HTTPException(422, "export_selection_empty")
    source_rows = [r for r in rows if r["id"] in chosen]
    payload = {
        "format": 1,
        "kind": "sources",
        "scope": "configuration",
        "exported_at": now().isoformat(),
        "sources": [_config_row(r) for r in source_rows],
    }
    if "kev" in catalog_sync:
        payload["catalog_sync"] = [KEV_CATALOG_EXPORT]
    raw = json.dumps(payload, separators=(",", ":"), default=str).encode()
    _size_check(raw)
    with engine().begin() as db:
        record(db, actor, "export.sources", str(len(chosen)))
    stamp = datetime.now().strftime("%Y%m%d")
    return raw, f"lantern-source-config-{stamp}.json", "application/json"
