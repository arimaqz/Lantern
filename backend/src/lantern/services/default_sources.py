"""Install the bundled default source catalog (idempotent by normalized URL)."""

import uuid

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import insert as pg_insert

from lantern.db.schema import app_settings, now, sources
from lantern.domain.content import PolicyError
from lantern.domain.default_sources import CATALOG_VERSION, DEFAULT_SOURCES
from lantern.domain.social import normalize_source
from lantern.domain.youtube import source_identity_key

# Catalog v8 briefly auto-installed these; v9 moves them to SUGGESTED_SOURCES only.
_CATALOG_V8_BUNDLED_YOUTUBE_CHANNELS: tuple[str, ...] = (
    "https://www.youtube.com/channel/UCa6eh7gCkpPo5XXUDfygQQA",
    "https://www.youtube.com/channel/UCW6MNdOsqv2E9AjQkv9we7A",
    "https://www.youtube.com/channel/UCJ2U9Dq9NckqHMbcUupgF0A",
)

RETIRED_CATALOG_URLS: tuple[str, ...] = (
    "https://isc.sans.edu/rssfeed_full.xml",
    "https://vulners.com/rss.xml",
    "https://access.redhat.com/security/data/cve.rss",
    "https://github.com/blog/security-feed.atom",
    # Android Open Source publishes bulletins as HTML, not this feed (HTTP 404).
    "https://source.android.com/docs/security/bulletin/feeds.xml",
)

RETIRED_CATALOG_SOCIAL: tuple[tuple[str, str], ...] = (
    ("telegram", "@GOTOCVE"),
    ("telegram", "@CVEDetector"),
)


def archive_retired_catalog_urls(db) -> int:
    """Archive feeds removed from the bundled catalog (provenance preserved)."""
    urls: list[str] = []
    for raw in RETIRED_CATALOG_URLS:
        try:
            urls.append(normalize_source("rss", raw))
        except PolicyError:
            continue
    for kind, raw in RETIRED_CATALOG_SOCIAL:
        try:
            urls.append(normalize_source(kind, raw))
        except PolicyError:
            continue
    if not urls:
        return 0
    result = db.execute(
        sa.update(sources)
        .where(sources.c.url.in_(urls), sources.c.archived.is_(False))
        .values(archived=True, enabled=False, health="paused", safe_error_code="catalog_retired")
    )
    return result.rowcount or 0


def _catalog_version(db) -> int | None:
    row = db.scalar(
        sa.select(app_settings.c.value).where(app_settings.c.key == "default_source_catalog")
    )
    if not isinstance(row, dict):
        return None
    version = row.get("version")
    return version if isinstance(version, int) else None


def demote_catalog_v8_bundled_youtube(db) -> int:
    """Archive YouTube channels that catalog v8 installed but v9 offers only as suggestions."""
    if _catalog_version(db) != 8:
        return 0
    urls: list[str] = []
    for raw in _CATALOG_V8_BUNDLED_YOUTUBE_CHANNELS:
        try:
            urls.append(normalize_source("youtube", raw))
        except PolicyError:
            continue
    if not urls:
        return 0
    result = db.execute(
        sa.update(sources)
        .where(sources.c.url.in_(urls), sources.c.archived.is_(False))
        .values(archived=True, enabled=False, health="paused", safe_error_code="catalog_suggested")
    )
    return result.rowcount or 0


def ensure_default_sources(db) -> int:
    """Insert catalog sources missing from the database. Returns count created."""
    db.execute(
        sa.update(sources)
        .where(sources.c.adapter_type == "vx")
        .values(archived=True, enabled=False, health="paused", safe_error_code="vx_removed")
    )
    demote_catalog_v8_bundled_youtube(db)
    if _catalog_version(db) == CATALOG_VERSION:
        return 0
    active = (
        db.scalar(
            sa.select(sa.func.count()).select_from(sources).where(sources.c.archived.is_(False))
        )
        or 0
    )
    if active >= 1000:
        return 0
    existing = set(db.scalars(sa.select(sources.c.url)).all())
    created = 0
    for entry in DEFAULT_SOURCES:
        if active + created >= 1000:
            break
        try:
            url = normalize_source(entry["adapter_type"], entry["url"])
        except PolicyError:
            continue
        if url in existing:
            continue
        db.execute(
            sources.insert().values(
                id=uuid.uuid4(),
                name=entry["name"],
                adapter_type=entry["adapter_type"],
                url=url,
                identity_key=source_identity_key(url, entry["adapter_type"]),
                enabled=True,
                archived=False,
                config_version=1,
                interval_seconds=900,
                health="unverified",
                next_due_at=now(),
                failure_count=0,
                cve_mentions=True,
            )
        )
        existing.add(url)
        created += 1
    db.execute(
        pg_insert(app_settings)
        .values(key="default_source_catalog", value={"version": CATALOG_VERSION})
        .on_conflict_do_update(
            index_elements=[app_settings.c.key],
            set_={"value": {"version": CATALOG_VERSION}},
        )
    )
    return created
