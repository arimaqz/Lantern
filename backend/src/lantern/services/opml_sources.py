"""OPML RSS import preview/apply and export."""

from __future__ import annotations

from uuid import UUID

import sqlalchemy as sa
from fastapi import HTTPException

from lantern.db import engine
from lantern.db.schema import sources
from lantern.domain.content import PolicyError
from lantern.domain.opml import MAX_BYTES, parse_opml, render_opml
from lantern.services.reader import record
from lantern.services.source_catalog import insert_opml_source, resolve_source_submission


def preview_opml(actor: UUID, raw: bytes) -> dict:
    if len(raw) > MAX_BYTES:
        raise HTTPException(413, "opml_too_large")
    try:
        outlines = parse_opml(raw)
    except PolicyError as exc:
        raise HTTPException(422, str(exc)) from exc
    with engine().connect() as db:
        existing_by_url = {
            row["url"]: row
            for row in db.execute(
                sa.select(
                    sources.c.url,
                    sources.c.id,
                    sources.c.name,
                    sources.c.enabled,
                    sources.c.identity_key,
                ).where(sources.c.archived.is_(False))
            ).mappings()
        }
        existing_by_identity = {
            row["identity_key"]: row
            for row in db.execute(
                sa.select(
                    sources.c.url,
                    sources.c.id,
                    sources.c.name,
                    sources.c.enabled,
                    sources.c.identity_key,
                ).where(sources.c.archived.is_(False))
            ).mappings()
        }
    seen_in_file: set[str] = set()
    duplicates_in_file: list[str] = []
    new_items: list[dict] = []
    duplicates: list[dict] = []
    title_updates: list[dict] = []
    invalid: list[dict] = []
    for outline in outlines:
        try:
            adapter_type, url, identity_key = resolve_source_submission(url=outline.url)
        except PolicyError as exc:
            invalid.append({"url": outline.url, "reason": str(exc)})
            continue
        file_key = identity_key if adapter_type == "youtube" else url
        if file_key in seen_in_file:
            duplicates_in_file.append(outline.url)
            continue
        seen_in_file.add(file_key)
        name = (outline.title or url)[:200]
        existing = existing_by_url.get(url) or existing_by_identity.get(identity_key)
        if existing:
            entry = {
                "url": url,
                "existing_name": existing["name"],
                "folder_path": list(outline.folder_path),
            }
            duplicates.append(entry)
            if name != existing["name"]:
                title_updates.append(
                    {
                        **entry,
                        "proposed_name": name,
                        "enabled": existing["enabled"],
                    }
                )
        else:
            new_items.append(
                {
                    "name": name,
                    "url": url,
                    "adapter_type": adapter_type,
                    "folder_path": list(outline.folder_path),
                }
            )
    return {
        "new": new_items,
        "duplicates": duplicates,
        "duplicates_in_file": duplicates_in_file,
        "title_updates": title_updates,
        "invalid": invalid,
        "folder_note": (
            "Lantern stores RSS sources flat; folder paths are shown for reference only."
        ),
    }


def apply_opml(actor: UUID, raw: bytes, *, update_existing: bool = False) -> dict:
    preview = preview_opml(actor, raw)
    stats = {"created": 0, "updated": 0, "skipped": 0}
    with engine().begin() as db:
        for item in preview["new"]:
            if insert_opml_source(db, name=item["name"], url=item["url"]):
                stats["created"] += 1
            else:
                stats["skipped"] += 1
        if update_existing:
            for change in preview["title_updates"]:
                updated = db.execute(
                    sources.update()
                    .where(sources.c.url == change["url"])
                    .values(name=change["proposed_name"])
                ).rowcount
                if updated:
                    stats["updated"] += 1
                else:
                    stats["skipped"] += 1
        else:
            stats["skipped"] += len(preview["duplicates"])
        record(db, actor, "import.opml", str(stats["created"]))
    return stats


def export_opml_rss(
    actor: UUID,
    groups: list[str],
    source_ids: list[UUID] | None,
) -> tuple[bytes, str]:
    if source_ids:
        allowed = True
    else:
        allowed = "rss" in groups
    if not allowed:
        raise HTTPException(404, "no_rss_sources")
    with engine().connect() as db:
        stmt = sa.select(sources.c.name, sources.c.url).where(
            sources.c.archived.is_(False),
            sources.c.adapter_type == "rss",
        )
        if source_ids:
            stmt = stmt.where(sources.c.id.in_(source_ids))
        rows = [dict(r) for r in db.execute(stmt.order_by(sources.c.name)).mappings()]
    if not rows:
        raise HTTPException(404, "no_rss_sources")
    body = render_opml([{"title": row["name"], "url": row["url"]} for row in rows]).encode("utf-8")
    with engine().begin() as db:
        record(db, actor, "export.opml", str(len(rows)))
    return body, "lantern-subscriptions.opml"
