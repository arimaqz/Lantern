"""CVE catalog queries for the reader API."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date, datetime

import sqlalchemy as sa
from fastapi import HTTPException

from lantern.db import engine
from lantern.db.schema import (
    cisa_kev,
    cves,
    entries,
    item_cve_mentions,
    items,
    now,
    sources,
    summaries,
)
from lantern.domain.content import PolicyError
from lantern.domain.cve import cve_headline, normalize_cve_id, nvd_detail_url
from lantern.domain.cve_intelligence import (
    SQL_TITLE_REGISTRY_PATTERNS,
    is_registry_style_title,
    registry_feed_url_set,
)
from lantern.domain.windows import bounds, kev_date_bounds
from lantern.services.cve_catalog_status import catalog_sync_status

_REGISTRY_SOURCE_URLS = registry_feed_url_set()


def _intelligence_mention_filters() -> list:
    """Match items from All intelligence, not CVE registry / aggregator rows."""
    filters = [
        sources.c.adapter_type != "nvd",
        sources.c.cve_mentions.is_(True),
        sources.c.archived.is_(False),
    ]
    if _REGISTRY_SOURCE_URLS:
        filters.append(sources.c.url.not_in(tuple(_REGISTRY_SOURCE_URLS)))
    for pattern in SQL_TITLE_REGISTRY_PATTERNS:
        filters.append(sa.not_(items.c.title.op("~*")(pattern)))
    return filters


def _cursor_published(published_at: datetime, cve_id: str) -> str:
    return f"{published_at.isoformat()}|{cve_id}"


def _cursor_kev(date_added: date, cve_id: str) -> str:
    return f"{date_added.isoformat()}|{cve_id}"


def sync_status() -> dict:
    return catalog_sync_status()


def _mention_subqueries(cve_id_col):
    mention = (
        sa.select(sa.literal(1))
        .select_from(
            item_cve_mentions.join(items, items.c.id == item_cve_mentions.c.item_id)
            .join(entries, entries.c.item_id == item_cve_mentions.c.item_id)
            .join(sources, sources.c.id == entries.c.source_id)
        )
        .where(
            item_cve_mentions.c.cve_id == cve_id_col,
            *_intelligence_mention_filters(),
        )
        .correlate_except(
            item_cve_mentions,
            items,
            entries,
            sources,
        )
        .exists()
    )
    cited = (
        sa.select(sa.literal(1))
        .select_from(
            item_cve_mentions.join(summaries, summaries.c.item_id == item_cve_mentions.c.item_id)
        )
        .where(item_cve_mentions.c.cve_id == cve_id_col)
        .correlate_except(item_cve_mentions, summaries)
        .exists()
    )
    return mention, cited


def _row_payload(row: dict, news_titles: dict, news_mentions: dict) -> dict:
    cve_id = row["cve_id"]
    nvd_summary = row.get("nvd_summary")
    summary = nvd_summary or row.get("kev_description") or ""
    title = cve_headline(nvd_summary) if nvd_summary else row.get("kev_description")
    if title and len(title) > 200:
        title = title[:197].rstrip() + "…"
    kev_known = row.get("kev_date_added") is not None
    return {
        "cve_id": cve_id,
        "title": title,
        "published_at": row.get("published_at"),
        "modified_at": row.get("modified_at"),
        "summary": summary,
        "severity": row.get("severity") or "unknown",
        "cvss_score": float(row["cvss_score"]) if row.get("cvss_score") is not None else None,
        "cvss_version": row.get("cvss_version"),
        "nvd_url": row.get("nvd_url"),
        "nvd_present": row.get("published_at") is not None,
        "known_exploited": kev_known,
        "kev_date_added": row.get("kev_date_added"),
        "kev_due_date": row.get("kev_due_date"),
        "kev_required_action": row.get("kev_required_action"),
        "kev_ransomware_use": row.get("kev_ransomware_use"),
        "kev_source_url": row.get("kev_source_url"),
        "cited_in_summary": bool(row.get("cited_in_summary")),
        "news_titles": news_titles.get(cve_id, []),
        "news_mentions": news_mentions.get(cve_id, []),
        "in_news": bool(news_mentions.get(cve_id)),
        "kev_vendor_project": row.get("kev_vendor_project"),
        "kev_product": row.get("kev_product"),
    }


def _resolve_exact_cve_id(q: str) -> str | None:
    candidate = q.strip()
    if not candidate:
        return None
    try:
        return normalize_cve_id(candidate)
    except PolicyError:
        return None


def get_cve_detail(cve_id: str) -> dict:
    try:
        normalized = normalize_cve_id(cve_id)
    except PolicyError as exc:
        raise HTTPException(422, "invalid_cve_id") from exc
    with engine().connect() as db:
        nvd = db.execute(sa.select(cves).where(cves.c.cve_id == normalized)).mappings().first()
        kev = (
            db.execute(sa.select(cisa_kev).where(cisa_kev.c.cve_id == normalized))
            .mappings()
            .first()
        )
        if not nvd and not kev:
            raise HTTPException(404, "not_found")
        cited_hit = bool(
            db.scalar(
                sa.select(sa.literal(1))
                .select_from(
                    item_cve_mentions.join(
                        summaries, summaries.c.item_id == item_cve_mentions.c.item_id
                    )
                )
                .where(item_cve_mentions.c.cve_id == normalized)
                .limit(1)
            )
        )
        row = {
            "cve_id": normalized,
            "published_at": nvd["published_at"] if nvd else None,
            "modified_at": nvd["modified_at"] if nvd else None,
            "nvd_summary": nvd["summary"] if nvd else None,
            "severity": nvd["severity"] if nvd else None,
            "cvss_score": nvd["cvss_score"] if nvd else None,
            "cvss_version": nvd["cvss_version"] if nvd else None,
            "nvd_url": nvd["nvd_url"] if nvd else None,
            "kev_date_added": kev["date_added"] if kev else None,
            "kev_due_date": kev["due_date"] if kev else None,
            "kev_required_action": kev["required_action"] if kev else None,
            "kev_ransomware_use": kev["ransomware_use"] if kev else None,
            "kev_source_url": kev["source_url"] if kev else None,
            "kev_description": kev["short_description"] if kev else None,
            "kev_vendor_project": kev["vendor_project"] if kev else None,
            "kev_product": kev["product"] if kev else None,
            "cited_in_summary": cited_hit,
        }
        news_titles: dict[str, list[str]] = {normalized: []}
        news_mentions: dict[str, list[dict]] = {normalized: []}
        mentions = db.execute(
            sa.select(
                item_cve_mentions.c.cve_id,
                items.c.id.label("item_id"),
                items.c.title,
                items.c.published_at,
                sa.func.min(entries.c.original_url).label("original_url"),
            )
            .join(items, items.c.id == item_cve_mentions.c.item_id)
            .join(entries, entries.c.item_id == items.c.id)
            .join(sources, sources.c.id == entries.c.source_id)
            .where(
                item_cve_mentions.c.cve_id == normalized,
                *_intelligence_mention_filters(),
            )
            .group_by(
                item_cve_mentions.c.cve_id,
                items.c.id,
                items.c.title,
                items.c.published_at,
                items.c.first_seen_at,
            )
            .order_by(items.c.published_at.desc().nullslast(), items.c.first_seen_at.desc())
            .limit(20)
        ).mappings()
        for mention in mentions:
            title = mention["title"]
            if is_registry_style_title(title):
                continue
            news_mentions[normalized].append(
                {
                    "item_id": str(mention["item_id"]),
                    "title": title,
                    "original_url": mention["original_url"],
                    "published_at": mention["published_at"],
                }
            )
            if title not in news_titles[normalized]:
                news_titles[normalized].append(title)
        payload = _row_payload(dict(row), news_titles, news_mentions)
        if not payload.get("nvd_url") and payload.get("nvd_present"):
            payload["nvd_url"] = nvd_detail_url(normalized)
        return payload


def cve_exists(cve_id: str) -> bool:
    with engine().connect() as db:
        in_nvd = db.scalar(sa.select(cves.c.cve_id).where(cves.c.cve_id == cve_id))
        in_kev = db.scalar(sa.select(cisa_kev.c.cve_id).where(cisa_kev.c.cve_id == cve_id))
        return bool(in_nvd or in_kev)


def list_cves(
    *,
    owner_id,
    q: str = "",
    severities: Sequence[str] | None = None,
    period: str = "30d",
    timezone: str = "UTC",
    in_news: str = "",
    known_exploited: str = "",
    sort: str = "published",
    cursor: str | None = None,
    limit: int = 50,
) -> dict:
    if limit < 1 or limit > 100:
        raise PolicyError("invalid_limit")
    allowed = {"critical", "high", "medium", "low", "unknown"}
    selected = list(dict.fromkeys(severities or []))
    for level in selected:
        if level not in allowed:
            raise PolicyError("invalid_severity")
    if in_news not in {"", "yes", "no"}:
        raise PolicyError("invalid_news_filter")
    if known_exploited not in {"", "yes", "no"}:
        raise PolicyError("invalid_known_exploited")
    if sort not in {"published", "kev_added"}:
        raise PolicyError("invalid_sort")
    if period not in {"today", "24h", "7d", "30d", "all"}:
        raise PolicyError("invalid_time_range")

    reference = now()
    if period in {"24h", "7d", "30d"}:
        from lantern.services.accounts import profile_window_timezone

        window_tz = profile_window_timezone(owner_id)
        start, end = bounds(period, timezone, reference, window_timezone=window_tz)
        kev_start, kev_end = kev_date_bounds(period, window_tz, reference)
    else:
        start, end = bounds(period, timezone, reference)
        kev_start, kev_end = kev_date_bounds(period, timezone, reference)

    if sort == "kev_added":
        mention, cited = _mention_subqueries(cisa_kev.c.cve_id)
        stmt = (
            sa.select(
                cisa_kev.c.cve_id,
                cves.c.published_at,
                cves.c.modified_at,
                cves.c.summary.label("nvd_summary"),
                cves.c.severity,
                cves.c.cvss_score,
                cves.c.cvss_version,
                cves.c.nvd_url,
                cisa_kev.c.date_added.label("kev_date_added"),
                cisa_kev.c.due_date.label("kev_due_date"),
                cisa_kev.c.required_action.label("kev_required_action"),
                cisa_kev.c.ransomware_use.label("kev_ransomware_use"),
                cisa_kev.c.source_url.label("kev_source_url"),
                cisa_kev.c.short_description.label("kev_description"),
                cited.label("cited_in_summary"),
            )
            .select_from(cisa_kev)
            .outerjoin(cves, cves.c.cve_id == cisa_kev.c.cve_id)
        )
        if kev_start is not None and kev_end is not None:
            stmt = stmt.where(
                cisa_kev.c.date_added >= kev_start,
                cisa_kev.c.date_added <= kev_end,
            )
        order_cols = (cisa_kev.c.date_added.desc(), cisa_kev.c.cve_id.desc())
    else:
        mention, cited = _mention_subqueries(cves.c.cve_id)
        stmt = (
            sa.select(
                cves.c.cve_id,
                cves.c.published_at,
                cves.c.modified_at,
                cves.c.summary.label("nvd_summary"),
                cves.c.severity,
                cves.c.cvss_score,
                cves.c.cvss_version,
                cves.c.nvd_url,
                cisa_kev.c.date_added.label("kev_date_added"),
                cisa_kev.c.due_date.label("kev_due_date"),
                cisa_kev.c.required_action.label("kev_required_action"),
                cisa_kev.c.ransomware_use.label("kev_ransomware_use"),
                cisa_kev.c.source_url.label("kev_source_url"),
                cisa_kev.c.short_description.label("kev_description"),
                mention.label("in_news_probe"),
                cited.label("cited_in_summary"),
            )
            .select_from(cves)
            .outerjoin(cisa_kev, cisa_kev.c.cve_id == cves.c.cve_id)
        )
        if start:
            stmt = stmt.where(cves.c.published_at >= start, cves.c.published_at < end)
        order_cols = (cves.c.published_at.desc(), cves.c.cve_id.desc())

    if selected:
        stmt = stmt.where(sa.func.coalesce(cves.c.severity, "unknown").in_(selected))
    if known_exploited == "yes":
        stmt = stmt.where(cisa_kev.c.cve_id.isnot(None))
    elif known_exploited == "no":
        stmt = stmt.where(cisa_kev.c.cve_id.is_(None))

    if q:
        if sort == "kev_added":
            stmt = stmt.where(
                sa.or_(
                    cisa_kev.c.cve_id.ilike(f"%{q}%"),
                    cisa_kev.c.short_description.ilike(f"%{q}%"),
                    cves.c.search_vector.op("@@")(sa.func.websearch_to_tsquery("simple", q)),
                )
            )
        else:
            tsquery = sa.func.websearch_to_tsquery("simple", q)
            stmt = stmt.where(cves.c.search_vector.op("@@")(tsquery))

    if in_news == "yes":
        stmt = stmt.where(mention)
    elif in_news == "no":
        stmt = stmt.where(sa.not_(mention))

    count_stmt = stmt

    if cursor:
        try:
            stamp, cve_id = cursor.split("|", 1)
            if sort == "kev_added":
                marker_date = date.fromisoformat(stamp)
                stmt = stmt.where(
                    sa.tuple_(cisa_kev.c.date_added, cisa_kev.c.cve_id)
                    < sa.tuple_(sa.literal(marker_date), sa.literal(cve_id))
                )
            else:
                marker = datetime.fromisoformat(stamp)
                if marker.tzinfo is None:
                    raise ValueError()
                stmt = stmt.where(
                    sa.tuple_(cves.c.published_at, cves.c.cve_id)
                    < sa.tuple_(sa.literal(marker), sa.literal(cve_id))
                )
        except ValueError:
            raise HTTPException(422, "invalid_cursor") from None

    with engine().connect() as db:
        total = db.scalar(sa.select(sa.func.count()).select_from(count_stmt.subquery())) or 0
        rows = [dict(r) for r in db.execute(stmt.order_by(*order_cols).limit(limit + 1)).mappings()]

    more = len(rows) > limit
    rows = rows[:limit]
    if sort == "kev_added":
        next_cursor = (
            _cursor_kev(rows[-1]["kev_date_added"], rows[-1]["cve_id"]) if more and rows else None
        )
    else:
        next_cursor = (
            _cursor_published(rows[-1]["published_at"], rows[-1]["cve_id"])
            if more and rows and rows[-1]["published_at"]
            else None
        )

    cve_ids = [row["cve_id"] for row in rows]
    news_titles: dict[str, list[str]] = {cve_id: [] for cve_id in cve_ids}
    news_mentions: dict[str, list[dict]] = {cve_id: [] for cve_id in cve_ids}
    if cve_ids:
        with engine().connect() as db:
            mentions = db.execute(
                sa.select(
                    item_cve_mentions.c.cve_id,
                    items.c.id.label("item_id"),
                    items.c.title,
                    items.c.published_at,
                    sa.func.min(entries.c.original_url).label("original_url"),
                )
                .join(items, items.c.id == item_cve_mentions.c.item_id)
                .join(entries, entries.c.item_id == items.c.id)
                .join(sources, sources.c.id == entries.c.source_id)
                .where(
                    item_cve_mentions.c.cve_id.in_(cve_ids),
                    *_intelligence_mention_filters(),
                )
                .group_by(
                    item_cve_mentions.c.cve_id,
                    items.c.id,
                    items.c.title,
                    items.c.published_at,
                    items.c.first_seen_at,
                )
                .order_by(
                    item_cve_mentions.c.cve_id,
                    items.c.published_at.desc().nullslast(),
                    items.c.first_seen_at.desc(),
                )
            ).mappings()
            seen_items: dict[str, set] = {cve_id: set() for cve_id in cve_ids}
            for row in mentions:
                cve_id = row["cve_id"]
                item_id = row["item_id"]
                if item_id in seen_items[cve_id]:
                    continue
                bucket = news_mentions.setdefault(cve_id, [])
                if len(bucket) >= 5:
                    continue
                title = row["title"]
                if is_registry_style_title(title):
                    continue
                seen_items[cve_id].add(item_id)
                bucket.append(
                    {
                        "item_id": str(item_id),
                        "title": title,
                        "original_url": row["original_url"],
                        "published_at": row["published_at"],
                    }
                )
                titles = news_titles.setdefault(cve_id, [])
                if title not in titles:
                    titles.append(title)

    items_out = []
    seen: set[str] = set()
    for cve_row in rows:
        cve_id = cve_row["cve_id"]
        if cve_id in seen:
            continue
        seen.add(cve_id)
        items_out.append(_row_payload(cve_row, news_titles, news_mentions))

    exact_cve_id = _resolve_exact_cve_id(q)
    exact_cve_available: str | None = None
    if exact_cve_id and not any(i["cve_id"] == exact_cve_id for i in items_out):
        if cve_exists(exact_cve_id):
            exact_cve_available = exact_cve_id

    return {
        "items": items_out,
        "next_cursor": next_cursor,
        "total": total,
        "sync": sync_status(),
        "exact_cve_available": exact_cve_available,
    }
