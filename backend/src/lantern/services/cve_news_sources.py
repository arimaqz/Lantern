"""Install CVE news intelligence feeds and keep catalog CVE IDs unique."""

import uuid
from datetime import datetime

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import insert as pg_insert

from lantern.db.schema import app_settings, cves, item_cve_mentions, now, sources
from lantern.domain.content import PolicyError
from lantern.domain.cve import normalize_cve_id
from lantern.domain.cve_news_sources import CVE_NEWS_CATALOG_VERSION, CVE_NEWS_SOURCES
from lantern.domain.social import normalize_source
from lantern.domain.youtube import source_identity_key

RETIRED_CVE_NEWS_URLS: tuple[str, ...] = (
    # Mozilla retired this Atom feed (HTTP 404 as of 2026).
    "https://www.mozilla.org/en-US/security/advisories/feed.xml",
)

# (old_url, new_url, display_name) — applied on API startup for existing rows.
CVE_NEWS_URL_MIGRATIONS: tuple[tuple[str, str, str], ...] = (
    (
        "https://www.mandiant.com/resources/blog/rss.xml",
        "https://cloudblog.withgoogle.com/topics/threat-intelligence/rss/",
        "Google Threat Intelligence",
    ),
)


def archive_retired_cve_news_urls(db) -> int:
    urls: list[str] = []
    for raw in RETIRED_CVE_NEWS_URLS:
        try:
            urls.append(normalize_source("rss", raw))
        except PolicyError:
            continue
    if not urls:
        return 0
    result = db.execute(
        sa.update(sources)
        .where(sources.c.url.in_(urls), sources.c.archived.is_(False))
        .values(
            archived=True,
            enabled=False,
            health="paused",
            safe_error_code="catalog_retired",
        )
    )
    return result.rowcount or 0


def apply_cve_news_url_migrations(db) -> int:
    updated = 0
    for old_raw, new_raw, name in CVE_NEWS_URL_MIGRATIONS:
        try:
            old_url = normalize_source("rss", old_raw)
            new_url = normalize_source("rss", new_raw)
        except PolicyError:
            continue
        row = db.execute(sa.select(sources).where(sources.c.url == old_url)).mappings().first()
        if not row:
            continue
        if row["archived"]:
            continue
        collision = db.scalar(
            sa.select(sources.c.id).where(sources.c.url == new_url, sources.c.id != row["id"])
        )
        if collision:
            db.execute(
                sources.update()
                .where(sources.c.id == row["id"])
                .values(
                    archived=True,
                    enabled=False,
                    health="paused",
                    safe_error_code="catalog_retired",
                )
            )
            db.execute(
                sources.update()
                .where(sources.c.id == collision)
                .values(
                    name=name,
                    enabled=True,
                    archived=False,
                    health="unverified",
                    safe_error_code=None,
                    etag=None,
                    last_modified=None,
                    failure_count=0,
                )
            )
            updated += 1
            continue
        db.execute(
            sources.update()
            .where(sources.c.id == row["id"])
            .values(
                url=new_url,
                name=name,
                health="unverified",
                safe_error_code=None,
                etag=None,
                last_modified=None,
                failure_count=0,
            )
        )
        updated += 1
    return updated


def ensure_cve_news_sources(db) -> int:
    """Insert CVE-oriented feeds; enable CVE news matching on new rows."""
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
    for entry in CVE_NEWS_SOURCES:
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
    if created:
        db.execute(
            pg_insert(app_settings)
            .values(
                key="cve_news_source_catalog",
                value={"version": CVE_NEWS_CATALOG_VERSION},
            )
            .on_conflict_do_update(
                index_elements=[app_settings.c.key],
                set_={"value": {"version": CVE_NEWS_CATALOG_VERSION}},
            )
        )
    return created


def dedupe_cve_catalog_rows(db) -> int:
    """Merge duplicate CVE IDs that differ only by formatting; keep the latest modified row."""
    rows = db.execute(sa.select(cves.c.cve_id, cves.c.modified_at)).mappings().all()
    groups: dict[str, list[tuple[str, datetime]]] = {}
    for row in rows:
        try:
            key = normalize_cve_id(row["cve_id"])
        except PolicyError:
            continue
        groups.setdefault(key, []).append((row["cve_id"], row["modified_at"]))
    removed = 0
    for canonical, members in groups.items():
        if len(members) <= 1:
            if members and members[0][0] != canonical:
                db.execute(
                    cves.update().where(cves.c.cve_id == members[0][0]).values(cve_id=canonical)
                )
            continue
        members.sort(key=lambda m: m[1], reverse=True)
        keep_id = members[0][0]
        if keep_id != canonical:
            db.execute(cves.update().where(cves.c.cve_id == keep_id).values(cve_id=canonical))
            keep_id = canonical
        for duplicate_id, _ in members[1:]:
            if duplicate_id == keep_id:
                continue
            dup_mentions = db.execute(
                sa.select(item_cve_mentions.c.item_id).where(
                    item_cve_mentions.c.cve_id == duplicate_id
                )
            ).scalars()
            for item_id in dup_mentions:
                db.execute(
                    pg_insert(item_cve_mentions)
                    .values(item_id=item_id, cve_id=keep_id)
                    .on_conflict_do_nothing()
                )
                db.execute(
                    item_cve_mentions.delete().where(
                        item_cve_mentions.c.item_id == item_id,
                        item_cve_mentions.c.cve_id == duplicate_id,
                    )
                )
            db.execute(cves.delete().where(cves.c.cve_id == duplicate_id))
            removed += 1
    return removed
