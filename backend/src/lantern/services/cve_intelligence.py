"""Operator policy for CVE registry feeds vs intelligence cross-links."""

from __future__ import annotations

import sqlalchemy as sa

from lantern.db.schema import entries, item_cve_mentions, items, sources
from lantern.domain.cve_intelligence import SQL_TITLE_REGISTRY_PATTERNS, registry_feed_url_set


def apply_registry_feed_policy(db) -> int:
    """CVE registry feeds do not count as news mentions (Vulners, raw CVE RSS)."""
    urls = registry_feed_url_set()
    touched = 0
    if urls:
        result = db.execute(
            sa.update(sources)
            .where(sources.c.url.in_(urls), sources.c.archived.is_(False))
            .values(cve_mentions=False)
        )
        touched += result.rowcount or 0
    touched += purge_registry_item_mentions(db)
    return touched


def purge_registry_item_mentions(db) -> int:
    """Drop CVE links that only exist because of registry/aggregator rows."""
    removed = 0
    for pattern in SQL_TITLE_REGISTRY_PATTERNS:
        result = db.execute(
            item_cve_mentions.delete().where(
                item_cve_mentions.c.item_id.in_(
                    sa.select(items.c.id).where(items.c.title.op("~*")(pattern))
                )
            )
        )
        removed += result.rowcount or 0

    registry = registry_feed_url_set()
    if registry:
        intel = (
            sa.select(entries.c.item_id)
            .join(sources, sources.c.id == entries.c.source_id)
            .where(
                sources.c.url.not_in(tuple(registry)),
                sources.c.adapter_type != "nvd",
                sources.c.archived.is_(False),
            )
            .distinct()
        )
        result = db.execute(
            item_cve_mentions.delete().where(
                item_cve_mentions.c.item_id.not_in(intel),
                item_cve_mentions.c.item_id.in_(
                    sa.select(entries.c.item_id)
                    .join(sources, sources.c.id == entries.c.source_id)
                    .where(sources.c.url.in_(tuple(registry)))
                ),
            )
        )
        removed += result.rowcount or 0
    return removed
