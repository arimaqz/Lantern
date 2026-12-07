"""Evaluate watchlist rules against catalog and feed items."""

from __future__ import annotations

import json
from collections.abc import Callable
from uuid import UUID

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import insert

from lantern.db import engine
from lantern.db.schema import (
    cisa_kev,
    cves,
    entries,
    item_cve_mentions,
    items,
    now,
    sources,
    watchlist_inbox,
    watchlist_rules,
    watchlists,
)
from lantern.domain.cve_intelligence import is_registry_style_title
from lantern.domain.watchlists import (
    inbox_dedupe_key_cve,
    inbox_dedupe_key_item,
)
from lantern.services.cve import _intelligence_mention_filters

MATCH_LIMIT = 200


def _literal_contains(column, value: str):
    """Case-folded substring match. % and _ are literals, not LIKE wildcards."""
    return sa.func.lower(column).contains(value, autoescape=True)


def _visible_item_query():
    return (
        sa.select(
            items.c.id,
            items.c.title,
            item_cve_mentions.c.cve_id,
        )
        .select_from(
            item_cve_mentions.join(items, items.c.id == item_cve_mentions.c.item_id)
            .join(entries, entries.c.item_id == items.c.id)
            .join(sources, sources.c.id == entries.c.source_id)
        )
        .where(*_intelligence_mention_filters())
        .group_by(items.c.id, items.c.title, item_cve_mentions.c.cve_id)
    )


def _public_report_query():
    """Eligible public reports. A CVE mention is optional and does not gate the row."""
    return (
        sa.select(
            items.c.id,
            items.c.title,
            sa.func.min(item_cve_mentions.c.cve_id).label("cve_id"),
        )
        .select_from(
            items.join(entries, entries.c.item_id == items.c.id)
            .join(sources, sources.c.id == entries.c.source_id)
            .outerjoin(item_cve_mentions, item_cve_mentions.c.item_id == items.c.id)
        )
        .where(*_intelligence_mention_filters())
        .group_by(items.c.id, items.c.title)
    )


def preview_matches(db, user_id: UUID, watchlist_id: UUID) -> dict:
    rules = [
        dict(r)
        for r in db.execute(
            sa.select(watchlist_rules).where(
                watchlist_rules.c.watchlist_id == watchlist_id,
                watchlist_rules.c.enabled.is_(True),
            )
        ).mappings()
    ]
    matches = _collect_matches(db, user_id, rules, respect_match_from=False)
    return {"matches": matches[:50], "total": len(matches)}


def _collect_matches(
    db,
    user_id: UUID,
    rules: list[dict],
    *,
    respect_match_from: bool,
    match_from=None,
) -> list[dict]:
    if not rules:
        return []
    out: list[dict] = []
    seen: set[str] = set()

    def add(match: dict) -> None:
        key = json.dumps(
            {
                "cve": match.get("cve_id"),
                "item": match.get("item_id"),
                "rule": match.get("rule_id"),
                "field": match.get("field"),
                "reason": match.get("reason"),
            },
            sort_keys=True,
        )
        if key in seen:
            return
        seen.add(key)
        out.append(match)

    for rule in rules:
        rtype = rule["rule_type"]
        value = rule["value"]
        base = {
            "rule_id": str(rule["id"]),
            "watchlist_id": str(rule["watchlist_id"]),
        }
        if rtype == "cve_id":
            in_catalog = db.scalar(
                sa.select(cisa_kev.c.cve_id).where(cisa_kev.c.cve_id == value)
            ) or db.scalar(sa.select(cves.c.cve_id).where(cves.c.cve_id == value))
            if in_catalog:
                add(
                    {
                        **base,
                        "cve_id": value,
                        "reason": f"Matched CVE ID {value}",
                        "field": "cve_id",
                    }
                )
            item_rows = db.execute(
                _visible_item_query().where(item_cve_mentions.c.cve_id == value).limit(MATCH_LIMIT)
            ).mappings()
            for row in item_rows:
                if is_registry_style_title(row["title"]):
                    continue
                add(
                    {
                        **base,
                        "item_id": str(row["id"]),
                        "cve_id": value,
                        "title": row["title"],
                        "reason": f"Matched CVE ID {value} in article",
                        "field": "cve_id",
                    }
                )
        elif rtype in {"vendor", "product"}:
            col = cisa_kev.c.vendor_project if rtype == "vendor" else cisa_kev.c.product
            rows = db.execute(
                sa.select(cisa_kev.c.cve_id, col)
                .where(sa.func.lower(col) == value)
                .limit(MATCH_LIMIT)
            ).mappings()
            label = "vendor" if rtype == "vendor" else "product"
            for row in rows:
                add(
                    {
                        **base,
                        "cve_id": row["cve_id"],
                        "reason": f"Matched {label} name in CISA KEV",
                        "field": rtype,
                    }
                )
        elif rtype == "keyword":
            kev_rows = db.execute(
                sa.select(cisa_kev.c.cve_id)
                .where(_literal_contains(cisa_kev.c.short_description, value))
                .limit(MATCH_LIMIT)
            ).mappings()
            for row in kev_rows:
                add(
                    {
                        **base,
                        "cve_id": row["cve_id"],
                        "reason": "Matched keyword in CISA KEV description",
                        "field": "keyword",
                    }
                )
            nvd_rows = db.execute(
                sa.select(cves.c.cve_id)
                .where(cves.c.search_vector.op("@@")(sa.func.plainto_tsquery("simple", value)))
                .limit(MATCH_LIMIT)
            ).mappings()
            for row in nvd_rows:
                add(
                    {
                        **base,
                        "cve_id": row["cve_id"],
                        "reason": "Matched keyword in NVD summary",
                        "field": "keyword",
                    }
                )
            item_rows = db.execute(
                _public_report_query()
                .where(
                    sa.or_(
                        _literal_contains(items.c.title, value),
                        _literal_contains(sa.func.coalesce(items.c.text, ""), value),
                    )
                )
                .limit(MATCH_LIMIT)
            ).mappings()
            for row in item_rows:
                if is_registry_style_title(row["title"]):
                    continue
                add(
                    {
                        **base,
                        "item_id": str(row["id"]),
                        "title": row["title"],
                        "reason": "Matched keyword in article title or description",
                        "field": "keyword",
                    }
                )
    if respect_match_from and match_from is not None:
        filtered: list[dict] = []
        for match in out:
            if match.get("item_id"):
                seen_at = db.scalar(
                    sa.select(sa.func.max(items.c.first_seen_at)).where(
                        items.c.id == match["item_id"]
                    )
                )
                if seen_at and seen_at >= match_from:
                    filtered.append(match)
                continue
            cve_id = match.get("cve_id")
            if not cve_id:
                continue
            kev_at = db.scalar(sa.select(cisa_kev.c.synced_at).where(cisa_kev.c.cve_id == cve_id))
            nvd_at = db.scalar(sa.select(cves.c.synced_at).where(cves.c.cve_id == cve_id))
            stamps = [t for t in (kev_at, nvd_at) if t is not None]
            observed = max(stamps) if stamps else None
            if observed and observed >= match_from:
                filtered.append(match)
        out = filtered
    return out


def _merge_reasons(existing: list, incoming: list) -> list:
    seen = {json.dumps(r, sort_keys=True) for r in existing}
    merged = list(existing)
    for reason in incoming:
        key = json.dumps(reason, sort_keys=True)
        if key not in seen:
            seen.add(key)
            merged.append(reason)
    return merged


def persist_matches(db, user_id: UUID, matches: list[dict]) -> int:
    written = 0
    current = now()
    grouped: dict[str, list[dict]] = {}
    for match in matches:
        if "cve_id" in match and "item_id" not in match:
            key = inbox_dedupe_key_cve(match["cve_id"])
        elif "item_id" in match:
            key = inbox_dedupe_key_item(match["item_id"])
        else:
            continue
        grouped.setdefault(key, []).append(match)

    for dedupe_key, group in grouped.items():
        cve_id = group[0].get("cve_id")
        item_id = group[0].get("item_id")
        title = group[0].get("title") or cve_id or "Watchlist match"
        reasons = [
            {
                "watchlist_id": m["watchlist_id"],
                "rule_id": m["rule_id"],
                "field": m["field"],
                "reason": m["reason"],
            }
            for m in group
        ]
        inserted_id = db.scalar(
            insert(watchlist_inbox)
            .values(
                user_id=user_id,
                dedupe_key=dedupe_key,
                cve_id=cve_id,
                item_id=item_id,
                title=title[:500],
                match_reasons=reasons,
                article_refs=[],
                created_at=current,
                updated_at=current,
            )
            .on_conflict_do_nothing(constraint="uq_watchlist_inbox_user_dedupe")
            .returning(watchlist_inbox.c.id)
        )
        if inserted_id is not None:
            written += 1
            continue
        row = (
            db.execute(
                sa.select(watchlist_inbox)
                .where(
                    watchlist_inbox.c.user_id == user_id,
                    watchlist_inbox.c.dedupe_key == dedupe_key,
                )
                .with_for_update()
            )
            .mappings()
            .first()
        )
        if not row:
            continue
        db.execute(
            watchlist_inbox.update()
            .where(watchlist_inbox.c.id == row["id"])
            .values(
                match_reasons=_merge_reasons(list(row["match_reasons"] or []), reasons),
                updated_at=current,
            )
        )
    return written


def run_matching(gate: Callable[..., bool] | None = None) -> int:
    total = 0
    with engine().begin() as db:
        lists = list(
            db.execute(
                sa.select(watchlists).where(
                    watchlists.c.enabled.is_(True),
                    watchlists.c.paused_at.is_(None),
                )
            ).mappings()
        )
        pending: list[tuple[UUID, list[dict]]] = []
        for wl in lists:
            rules = [
                dict(r)
                for r in db.execute(
                    sa.select(watchlist_rules).where(
                        watchlist_rules.c.watchlist_id == wl["id"],
                        watchlist_rules.c.enabled.is_(True),
                    )
                ).mappings()
            ]
            if not rules:
                continue
            for rule in rules:
                rule["watchlist_id"] = wl["id"]
            pending.append(
                (
                    wl["user_id"],
                    _collect_matches(
                        db,
                        wl["user_id"],
                        rules,
                        respect_match_from=True,
                        match_from=wl["match_from"],
                    ),
                )
            )
        # Fence is rechecked after collection and before writes, in this transaction.
        if gate is not None and not gate(db):
            return 0
        for user_id, matches in pending:
            total += persist_matches(db, user_id, matches)
    return total
