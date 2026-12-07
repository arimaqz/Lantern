"""Overview changes since the reader's last completed briefing."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import UUID

import sqlalchemy as sa
from fastapi import HTTPException

from lantern.db import engine
from lantern.db.schema import briefings, cisa_kev, entries, items, now, revisions
from lantern.services.stories import groups


def _latest_briefing_cutoff(owner: UUID) -> tuple[datetime, str, bool]:
    with engine().connect() as db:
        row = (
            db.execute(
                sa.select(briefings.c.window_end, briefings.c.title)
                .where(briefings.c.owner_id == owner)
                .order_by(briefings.c.window_end.desc())
                .limit(1)
            )
            .mappings()
            .first()
        )
    if row:
        return row["window_end"], f"Since briefing · {row['title']}", True
    cutoff = now() - timedelta(hours=24)
    return cutoff, "Last 24 hours (no completed briefing yet)", False


def _iso_z(moment: datetime) -> str:
    return moment.astimezone(UTC).isoformat().replace("+00:00", "Z")


def _item_urls(db, item_id) -> list[str]:
    return list(
        db.execute(sa.select(entries.c.original_url).where(entries.c.item_id == item_id))
        .scalars()
        .all()
    )


def since_briefing(
    owner: UUID,
    *,
    limit: int = 20,
    cutoff: datetime | None = None,
    as_of: datetime | None = None,
) -> dict:
    if limit < 1 or limit > 100:
        raise HTTPException(422, "invalid_limit")
    default_cutoff, label, has_completed_briefing = _latest_briefing_cutoff(owner)
    if cutoff is None:
        cutoff = default_cutoff
    if as_of is None:
        as_of = now()
    if as_of <= cutoff:
        raise HTTPException(422, "invalid_window")
    story_map = groups(owner)

    with engine().connect() as db:
        raw_new = [
            dict(r)
            for r in db.execute(
                sa.select(
                    items.c.id,
                    items.c.title,
                    items.c.first_seen_at,
                    items.c.published_at,
                )
                .where(
                    items.c.published_at.isnot(None),
                    items.c.published_at > cutoff,
                    items.c.published_at <= as_of,
                )
                .order_by(items.c.published_at.desc(), items.c.id.desc())
            ).mappings()
        ]
        update_rows = [
            dict(r)
            for r in db.execute(
                sa.select(
                    items.c.id,
                    items.c.title,
                    revisions.c.observed_at.label("updated_at"),
                    revisions.c.content_hash,
                )
                .join(revisions, revisions.c.item_id == items.c.id)
                .where(
                    revisions.c.observed_at > cutoff,
                    revisions.c.observed_at <= as_of,
                    items.c.published_at.isnot(None),
                    items.c.published_at <= cutoff,
                )
                .distinct(revisions.c.item_id)
                .order_by(
                    revisions.c.item_id,
                    revisions.c.observed_at.desc(),
                )
                .limit(500)
            ).mappings()
        ]
        kev_rows = [
            dict(r)
            for r in db.execute(
                sa.select(cisa_kev.c.cve_id, cisa_kev.c.date_added, cisa_kev.c.synced_at)
                .where(
                    cisa_kev.c.synced_at > cutoff,
                    cisa_kev.c.synced_at <= as_of,
                )
                .order_by(cisa_kev.c.synced_at.desc(), cisa_kev.c.cve_id.desc())
            ).mappings()
        ]

    seen_stories: set[str] = set()
    new_stories: list[dict] = []
    for row in raw_new:
        members = story_map.get(row["id"], (row["id"],))
        story_key = str(members[0])
        if story_key in seen_stories:
            continue
        seen_stories.add(story_key)
        with engine().connect() as db:
            urls = _item_urls(db, row["id"])
            other_ids = [m for m in members if m != row["id"]]
            prior_coverage = 0
            if other_ids:
                prior_coverage = int(
                    db.scalar(
                        sa.select(sa.func.count())
                        .select_from(items)
                        .where(
                            items.c.id.in_(other_ids),
                            items.c.published_at.isnot(None),
                            items.c.published_at <= cutoff,
                        )
                    )
                    or 0
                )
        kind = "story_coverage" if prior_coverage else "new_story"
        new_stories.append(
            {
                "item_id": str(row["id"]),
                "story_id": story_key,
                "story_size": len(members),
                "title": row["title"],
                "at": _iso_z(row["published_at"]),
                "kind": kind,
                "urls": urls[:3],
            }
        )

    updates: list[dict] = []
    seen_updates: set[str] = set()
    for row in update_rows:
        key = str(row["id"])
        if key in seen_updates:
            continue
        seen_updates.add(key)
        with engine().connect() as db:
            urls = _item_urls(db, row["id"])
        updates.append(
            {
                "item_id": key,
                "title": row["title"],
                "at": _iso_z(row["updated_at"]),
                "kind": "revision",
                "urls": urls[:3],
            }
        )

    fresh_rows = [row for row in new_stories if row["kind"] == "new_story"]
    coverage_rows = [row for row in new_stories if row["kind"] == "story_coverage"]
    fresh_stories_total = len(fresh_rows)
    coverage_stories_total = len(coverage_rows)
    new_stories_total = fresh_stories_total + coverage_stories_total
    updates_total = len(updates)
    kev_total = len(kev_rows)
    partial = (
        fresh_stories_total > limit
        or coverage_stories_total > limit
        or updates_total > limit
        or kev_total > limit
    )
    fresh_trimmed = fresh_rows[:limit]
    coverage_trimmed = coverage_rows[:limit]
    new_stories = fresh_trimmed + coverage_trimmed
    updates = updates[:limit]
    kev_trimmed = kev_rows[:limit]
    fresh_stories = len(fresh_trimmed)
    coverage_stories = len(coverage_trimmed)

    return {
        "label": label,
        "has_completed_briefing": has_completed_briefing,
        "cutoff": _iso_z(cutoff),
        "as_of": _iso_z(as_of),
        "counts": {
            "new_stories": len(new_stories),
            "updates": len(updates),
            "kev_additions": len(kev_trimmed),
            "new_stories_total": new_stories_total,
            "updates_total": updates_total,
            "kev_total": kev_total,
            "fresh_stories": fresh_stories,
            "fresh_stories_total": fresh_stories_total,
            "coverage_stories": coverage_stories,
            "coverage_stories_total": coverage_stories_total,
        },
        "partial": partial,
        "new_stories": new_stories,
        "updates": updates,
        "kev_additions": [
            {
                "cve_id": r["cve_id"],
                "kev_date_added": r["date_added"].isoformat(),
                "synced_at": r["synced_at"],
                "kind": "kev_added",
            }
            for r in kev_trimmed
        ],
    }
