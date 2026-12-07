"""Shared source identity resolution for imports and duplicate checks."""

from __future__ import annotations

from uuid import UUID

import sqlalchemy as sa
from fastapi import HTTPException

from lantern.db import engine
from lantern.db.schema import now, sources
from lantern.domain.content import PolicyError
from lantern.domain.default_sources import SUGGESTED_SOURCES
from lantern.domain.social import normalize_source
from lantern.domain.youtube import (
    channel_id_from_url,
    is_youtube_feed_url,
    source_identity_key,
)


def resolve_source_submission(*, url: str, adapter_type: str | None = None) -> tuple[str, str, str]:
    """Return adapter_type, normalized URL, and identity_key for a subscription URL."""
    if adapter_type == "youtube" or is_youtube_feed_url(url) or channel_id_from_url(url):
        normalized = normalize_source("youtube", url)
        return "youtube", normalized, source_identity_key(normalized, "youtube")
    normalized = normalize_source("rss", url)
    return "rss", normalized, source_identity_key(normalized, "rss")


def active_source_by_identity(db, identity_key: str) -> dict | None:
    row = (
        db.execute(
            sa.select(sources).where(
                sources.c.identity_key == identity_key,
                sources.c.archived.is_(False),
            )
        )
        .mappings()
        .first()
    )
    return dict(row) if row else None


def list_source_suggestions(actor: UUID | None = None) -> list[dict]:
    with engine().connect() as db:
        active_keys = set(
            db.scalars(sa.select(sources.c.identity_key).where(sources.c.archived.is_(False))).all()
        )
    suggestions: list[dict] = []
    for entry in SUGGESTED_SOURCES:
        try:
            adapter_type, url, identity_key = resolve_source_submission(
                url=entry["url"], adapter_type=entry["adapter_type"]
            )
        except PolicyError:
            continue
        if identity_key in active_keys:
            continue
        suggestions.append(
            {
                "name": entry["name"],
                "adapter_type": adapter_type,
                "url": url,
            }
        )
    return suggestions


def insert_opml_source(db, *, name: str, url: str) -> bool:
    try:
        adapter_type, normalized, identity_key = resolve_source_submission(url=url)
    except PolicyError:
        return False
    if active_source_by_identity(db, identity_key):
        return False
    existing = db.execute(sa.select(sources).where(sources.c.url == normalized)).mappings().first()
    if existing and not existing["archived"]:
        return False
    active = db.scalar(
        sa.select(sa.func.count()).select_from(sources).where(sources.c.archived.is_(False))
    )
    if (active or 0) >= 1000:
        raise HTTPException(429, "source_limit")
    db.execute(
        sources.insert().values(
            name=name[:200],
            url=normalized,
            adapter_type=adapter_type,
            identity_key=identity_key,
            enabled=True,
            archived=False,
            config_version=1,
            interval_seconds=900,
            health="unverified",
            next_due_at=now(),
            failure_count=0,
        )
    )
    return True
