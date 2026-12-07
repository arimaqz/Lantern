"""Link public intelligence items to CVE IDs found in title and text."""

from __future__ import annotations

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import insert

from lantern.db.schema import item_cve_mentions, items
from lantern.domain.content import PolicyError
from lantern.domain.digest_cluster import extract_cves


def sync_item_mentions(db, item_id, title: str, text: str) -> None:
    found = extract_cves(title, text)
    from lantern.domain.cve import normalize_cve_id

    normalized: set[str] = set()
    for raw in found:
        try:
            normalized.add(normalize_cve_id(raw))
        except PolicyError:
            continue
    if normalized:
        db.execute(
            item_cve_mentions.delete().where(
                item_cve_mentions.c.item_id == item_id,
                item_cve_mentions.c.cve_id.not_in(normalized),
            )
        )
    else:
        db.execute(item_cve_mentions.delete().where(item_cve_mentions.c.item_id == item_id))
    if not normalized:
        return
    db.execute(
        insert(item_cve_mentions)
        .values([{"item_id": item_id, "cve_id": cve_id} for cve_id in sorted(normalized)])
        .on_conflict_do_nothing()
    )


def backfill_batch(db, *, after_id=None, limit: int = 400) -> tuple[int, object | None]:
    stmt = sa.select(items.c.id, items.c.title, items.c.text).order_by(items.c.id)
    if after_id is not None:
        stmt = stmt.where(items.c.id > after_id)
    rows = db.execute(stmt.limit(limit)).mappings().all()
    for row in rows:
        sync_item_mentions(db, row["id"], row["title"], row["text"])
    last = rows[-1]["id"] if rows else None
    return len(rows), last
