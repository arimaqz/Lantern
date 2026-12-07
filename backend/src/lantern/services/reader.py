import uuid
from contextlib import nullcontext
from datetime import datetime, timedelta

import sqlalchemy as sa
from fastapi import HTTPException
from sqlalchemy.dialects.postgresql import insert

from lantern.ai.prompts import version_for
from lantern.db import engine
from lantern.db.news_time import publication_cursor, publication_order
from lantern.db.schema import (
    audit,
    briefings,
    entries,
    items,
    jobs,
    now,
    saved_collection_items,
    saved_collections,
    sources,
    states,
    summaries,
)
from lantern.domain.source_types import source_type
from lantern.domain.windows import bounds
from lantern.services.accounts import profile_window_timezone
from lantern.services.ai_config import selection
from lantern.services.user_prompts import effective, versions


def record(db, actor, action: str, target) -> None:
    db.execute(
        audit.insert().values(
            actor_id=actor, action=action, target_id=str(target), created_at=now()
        )
    )


def source_list() -> list[dict]:
    with engine().connect() as db:
        return [
            dict(r)
            for r in db.execute(
                sa.select(sources).where(sources.c.archived.is_(False)).order_by(sources.c.name)
            ).mappings()
        ]


def _fence_source_jobs(db, source_id) -> None:
    db.execute(
        jobs.update()
        .where(jobs.c.source_id == source_id, jobs.c.status.in_(["queued", "running"]))
        .values(
            status="cancelled",
            fence=jobs.c.fence + 1,
            finished_at=now(),
            lease_expires_at=None,
        )
    )


def _fence_cve_sync_jobs(db) -> None:
    db.execute(
        jobs.update()
        .where(jobs.c.kind == "cve_sync", jobs.c.status.in_(["queued", "running"]))
        .values(
            status="cancelled",
            fence=jobs.c.fence + 1,
            finished_at=now(),
            lease_expires_at=None,
        )
    )


def add_source(data: dict, actor) -> dict:
    from lantern.domain.youtube import source_identity_key

    with engine().begin() as db:
        identity_key = source_identity_key(data["url"], data["adapter_type"])
        existing = (
            db.execute(sa.select(sources).where(sources.c.url == data["url"])).mappings().first()
        )
        if existing and not existing["archived"]:
            raise HTTPException(409, "source_url_conflict")
        if (
            db.scalar(
                sa.select(sa.literal(1)).where(
                    sources.c.identity_key == identity_key,
                    sources.c.archived.is_(False),
                    sources.c.url != data["url"],
                )
            )
            is not None
        ):
            raise HTTPException(409, "source_url_conflict")
        count = db.scalar(
            sa.select(sa.func.count()).select_from(sources).where(sources.c.archived.is_(False))
        )
        if (count or 0) >= 1000:
            raise HTTPException(429, "source_limit")
        if existing:
            row = (
                db.execute(
                    sources.update()
                    .where(sources.c.id == existing["id"])
                    .values(
                        name=data["name"],
                        adapter_type=data["adapter_type"],
                        identity_key=identity_key,
                        interval_seconds=data.get("interval_seconds", existing["interval_seconds"]),
                        archived=False,
                        enabled=True,
                        health=(
                            "unverified" if existing["health"] == "paused" else existing["health"]
                        ),
                        config_version=existing["config_version"] + 1,
                    )
                    .returning(sources)
                )
                .mappings()
                .one()
            )
            record(db, actor, "source.restore", row["id"])
            return dict(row)
        row = (
            db.execute(
                sources.insert()
                .values(**data, identity_key=identity_key, next_due_at=now())
                .returning(sources)
            )
            .mappings()
            .one()
        )
        record(db, actor, "source.create", row["id"])
        return dict(row)


def remove_source(source_id, config_version: int, actor) -> dict:
    with engine().begin() as db:
        row = (
            db.execute(sa.select(sources).where(sources.c.id == source_id).with_for_update())
            .mappings()
            .first()
        )
        if not row:
            raise HTTPException(404, "source_not_found")
        if row["archived"]:
            raise HTTPException(409, "source_already_removed")
        if config_version != row["config_version"]:
            raise HTTPException(409, "source_version_conflict")
        _fence_source_jobs(db, source_id)
        result = (
            db.execute(
                sources.update()
                .where(sources.c.id == source_id)
                .values(
                    archived=True,
                    enabled=False,
                    health="paused",
                    safe_error_code=None,
                    config_version=row["config_version"] + 1,
                )
                .returning(sources)
            )
            .mappings()
            .one()
        )
        record(db, actor, "source.remove", source_id)
        return dict(result)


def change_source(source_id, changes: dict, actor) -> dict:
    with engine().begin() as db:
        row = (
            db.execute(sa.select(sources).where(sources.c.id == source_id).with_for_update())
            .mappings()
            .first()
        )
        if not row:
            raise HTTPException(404, "source_not_found")
        if changes.pop("config_version") != row["config_version"]:
            raise HTTPException(409, "source_version_conflict")
        changes["config_version"] = row["config_version"] + 1
        if changes.get("enabled") is False or changes.get("archived"):
            changes.update(enabled=False, health="paused")
            _fence_source_jobs(db, source_id)
            if row["adapter_type"] == "nvd":
                _fence_cve_sync_jobs(db)
        elif changes.get("enabled"):
            changes.update(health="unverified", next_due_at=now())
        result = (
            db.execute(
                sources.update()
                .where(sources.c.id == source_id)
                .values(**changes)
                .returning(sources)
            )
            .mappings()
            .one()
        )
        record(db, actor, "source.update", source_id)
        return dict(result)


def enqueue(kind: str, actor, source_id=None, item_id=None, *, force: bool = False) -> dict:
    with engine().begin() as db:
        if source_id:
            source = (
                db.execute(sa.select(sources).where(sources.c.id == source_id).with_for_update())
                .mappings()
                .first()
            )
            if not source or not source["enabled"] or source["archived"]:
                raise HTTPException(409, "source_not_active")
            if (
                source["health"] in {"rate_limited", "auth_required"}
                and source["next_due_at"] is not None
                and source["next_due_at"] > now()
            ):
                raise HTTPException(409, "source_in_backoff")
        if item_id:
            item = (
                db.execute(sa.select(items).where(items.c.id == item_id).with_for_update())
                .mappings()
                .first()
            )
            if not item:
                raise HTTPException(404, "item_not_found")
            if kind == "summary":
                selected = selection(db)
                recent = db.scalar(
                    sa.select(sa.func.count())
                    .select_from(jobs)
                    .where(
                        jobs.c.kind == "summary",
                        jobs.c.owner_id == actor,
                        jobs.c.run_after > now() - timedelta(minutes=15),
                    )
                )
                daily = db.scalar(
                    sa.select(sa.func.count())
                    .select_from(summaries)
                    .where(summaries.c.generated_at > now() - timedelta(days=1))
                )
                owned_today = db.scalar(
                    sa.select(sa.func.count())
                    .select_from(jobs)
                    .where(
                        jobs.c.kind == "summary",
                        jobs.c.owner_id == actor,
                        jobs.c.run_after > now() - timedelta(days=1),
                        sa.or_(
                            jobs.c.result.is_(None),
                            jobs.c.result["cached"].astext.is_distinct_from("true"),
                        ),
                    )
                )
                if (recent or 0) >= 20 or (owned_today or 0) >= 100 or (daily or 0) >= 500:
                    raise HTTPException(429, "summary_quota")
                cached = db.scalar(
                    sa.select(summaries.c.id).where(
                        summaries.c.item_id == item_id,
                        summaries.c.input_hash == item["content_hash"],
                        summaries.c.provider == selected["provider"],
                        summaries.c.model_id == selected["model"],
                        summaries.c.prompt_version
                        == version_for("summary", effective(actor, "summary", db)),
                    )
                )
                if cached and not force:
                    return dict(
                        db.execute(
                            jobs.insert()
                            .values(
                                kind="summary",
                                item_id=item_id,
                                owner_id=actor,
                                status="succeeded",
                                run_after=now(),
                                finished_at=now(),
                                idempotency_key=str(uuid.uuid4()),
                                result={"cached": True},
                            )
                            .returning(jobs)
                        )
                        .mappings()
                        .one()
                    )
        active_filter = [
            jobs.c.kind == kind,
            jobs.c.source_id == source_id,
            jobs.c.item_id == item_id,
            jobs.c.status.in_(["queued", "running"]),
        ]
        if kind == "summary":
            active_filter.append(jobs.c.owner_id == actor)
        active = db.execute(sa.select(jobs).where(*active_filter)).mappings().first()
        if active:
            return dict(active)
        if (
            db.scalar(
                sa.select(sa.func.count())
                .select_from(jobs)
                .where(jobs.c.status.in_(["queued", "running"]))
            )
            or 0
        ) >= 2000:
            raise HTTPException(429, "queue_full")
        row = (
            db.execute(
                jobs.insert()
                .values(
                    kind=kind,
                    source_id=source_id,
                    item_id=item_id,
                    owner_id=actor,
                    run_after=now(),
                    idempotency_key=str(uuid.uuid4()),
                )
                .returning(jobs)
            )
            .mappings()
            .one()
        )
        record(db, actor, "job.queue", row["id"])
        return dict(row)


def queue_verify(actor, source_ids: list[uuid.UUID] | None = None) -> dict:
    with engine().begin() as db:
        stmt = sa.select(sources.c.id).where(
            sources.c.archived.is_(False), sources.c.enabled.is_(True)
        )
        if source_ids:
            stmt = stmt.where(sources.c.id.in_(source_ids))
        ids = list(db.scalars(stmt).all())
    queued: list[dict] = []
    for source_id in ids:
        try:
            queued.append(enqueue("verify", actor, source_id=source_id))
        except HTTPException as exc:
            if exc.status_code != 429:
                raise
    return {
        "queued": len(queued),
        "jobs": [{"id": str(row["id"]), "source_id": str(row["source_id"])} for row in queued],
    }


def list_items(
    user_id,
    q: str = "",
    source: uuid.UUID | None = None,
    saved: bool = False,
    unread: bool = False,
    cursor: str | None = None,
    limit: int = 50,
    source_kind: str = "",
    period: str = "all",
    timezone: str = "UTC",
    grouped: bool = False,
    story=None,
    include_private: bool = False,
    private_channel: int | None = None,
    first_seen_after: datetime | None = None,
    first_seen_before: datetime | None = None,
    collection_id: uuid.UUID | None = None,
) -> dict:
    from lantern.db.schema import private_items
    from lantern.services.private_telegram import visible
    from lantern.services.stories import groups

    if collection_id is not None:
        with engine().connect() as db:
            if not db.scalar(
                sa.select(sa.literal(1)).where(
                    saved_collections.c.id == collection_id,
                    saved_collections.c.user_id == user_id,
                )
            ):
                raise HTTPException(404, "not_found")

    state = states.alias("state")
    stmt = sa.select(
        items.c.id,
        sa.literal("public").label("visibility"),
        items.c.title,
        items.c.published_at,
        items.c.first_seen_at,
        sa.func.left(items.c.text, 240).label("excerpt"),
        sa.func.coalesce(state.c.read, False).label("read"),
        sa.func.coalesce(state.c.saved, False).label("saved"),
        sa.func.coalesce(state.c.note, "").label("saved_note"),
    ).outerjoin(state, sa.and_(state.c.item_id == items.c.id, state.c.user_id == user_id))
    start = end = None
    if first_seen_after is not None or first_seen_before is not None:
        if first_seen_after is not None:
            stmt = stmt.where(items.c.first_seen_at > first_seen_after)
        if first_seen_before is not None:
            stmt = stmt.where(items.c.first_seen_at <= first_seen_before)
    else:
        if period in {"24h", "7d", "30d"}:
            start, end = bounds(
                period, timezone, now(), window_timezone=profile_window_timezone(user_id)
            )
        else:
            start, end = bounds(period, timezone, now())
        if start and collection_id is None:
            stmt = stmt.where(items.c.published_at >= start, items.c.published_at < end)
    if q:
        stmt = stmt.where(items.c.search_vector.op("@@")(sa.func.websearch_to_tsquery("simple", q)))
    if source:
        stmt = stmt.where(
            sa.exists(
                sa.select(entries.c.id).where(
                    entries.c.item_id == items.c.id, entries.c.source_id == source
                )
            )
        )
    if source_kind:
        host_x = entries.c.original_url.op("~*")(
            r"^https?://(www\.|mobile\.)?(x\.com|twitter\.com)(?::(?:80|443))?/"
        )
        host_tg = entries.c.original_url.op("~*")(
            r"^https?://(www\.)?(t\.me|telegram\.me|telegram\.org)(?::(?:80|443))?/"
        )
        kind = sa.case(
            (host_x, "x"),
            (host_tg, "telegram"),
            else_=sa.case(
                (
                    sources.c.adapter_type.in_(["rss", "telegram", "x", "youtube"]),
                    sources.c.adapter_type,
                ),
                else_="other",
            ),
        )
        stmt = stmt.where(
            sa.exists(
                sa.select(entries.c.id)
                .join(sources)
                .where(entries.c.item_id == items.c.id, kind == source_kind)
            )
        )
    if collection_id is not None:
        stmt = stmt.where(
            sa.exists(
                sa.select(sa.literal(1)).where(
                    saved_collection_items.c.collection_id == collection_id,
                    saved_collection_items.c.item_id == items.c.id,
                )
            )
        )
    elif saved:
        stmt = stmt.where(state.c.saved.is_(True))
    if unread:
        stmt = stmt.where(sa.func.coalesce(state.c.read, False).is_(False))
    if private_channel is not None:
        stmt = stmt.where(sa.false())
    if include_private and not story:
        private_stmt = sa.select(
            private_items.c.id,
            sa.literal("private").label("visibility"),
            private_items.c.title,
            private_items.c.published_at,
            private_items.c.first_seen_at,
            sa.func.left(private_items.c.text, 240).label("excerpt"),
            private_items.c.read,
            private_items.c.saved,
            sa.func.coalesce(private_items.c.saved_note, "").label("saved_note"),
        ).where(visible(user_id))
        if first_seen_after is not None:
            private_stmt = private_stmt.where(private_items.c.first_seen_at > first_seen_after)
        if first_seen_before is not None:
            private_stmt = private_stmt.where(private_items.c.first_seen_at <= first_seen_before)
        elif start and collection_id is None:
            private_stmt = private_stmt.where(
                private_items.c.published_at >= start, private_items.c.published_at < end
            )
        if q:
            private_stmt = private_stmt.where(
                sa.func.to_tsvector(
                    "simple", private_items.c.title + " " + private_items.c.text
                ).op("@@")(sa.func.websearch_to_tsquery("simple", q))
            )
        if source or source_kind not in {"", "telegram"}:
            private_stmt = private_stmt.where(sa.false())
        if private_channel is not None:
            private_stmt = private_stmt.where(private_items.c.channel_id == private_channel)
        if collection_id is not None:
            private_stmt = private_stmt.where(sa.false())
        elif saved:
            private_stmt = private_stmt.where(private_items.c.saved.is_(True))
        if unread:
            private_stmt = private_stmt.where(private_items.c.read.is_(False))
        combined = sa.union_all(stmt, private_stmt).subquery("visible_stream")
    else:
        combined = stmt.subquery("visible_stream")
    stmt = sa.select(combined)
    mapping = groups(user_id) if (grouped or story) else {}
    groups_to_rank = {group for group in mapping.values() if len(group) > 1} if grouped else set()
    if story:
        stmt = stmt.where(combined.c.id.in_(mapping.get(story, (story,))))
    with engine().connect() as db:
        total = db.scalar(sa.select(sa.func.count()).select_from(stmt.subquery())) or 0
        if groups_to_rank:
            group_id = sa.case(
                *[(combined.c.id.in_(group), sa.literal(group[0])) for group in groups_to_rank],
                else_=combined.c.id,
            )
            ranked = stmt.add_columns(
                sa.func.row_number()
                .over(
                    partition_by=group_id,
                    order_by=[
                        publication_order(combined.c.published_at).desc(),
                        combined.c.id.desc(),
                    ],
                )
                .label("position")
            ).subquery()
            stmt = sa.select(
                *[
                    ranked.c[name]
                    for name in (
                        "id",
                        "visibility",
                        "title",
                        "published_at",
                        "first_seen_at",
                        "excerpt",
                        "read",
                        "saved",
                        "saved_note",
                    )
                ]
            ).where(ranked.c.position == 1)
            stamp_col, id_col = publication_order(ranked.c.published_at), ranked.c.id
        else:
            stamp_col, id_col = publication_order(combined.c.published_at), combined.c.id
        if cursor:
            try:
                stamp, identity = cursor.split("|", 1)
                date = datetime.fromisoformat(stamp)
                if date.tzinfo is None:
                    raise ValueError()
                stmt = stmt.where(
                    sa.tuple_(stamp_col, id_col)
                    < sa.tuple_(sa.literal(date), sa.literal(uuid.UUID(identity)))
                )
            except ValueError:
                raise HTTPException(422, "invalid_cursor") from None
        rows = [
            dict(r)
            for r in db.execute(
                stmt.order_by(stamp_col.desc(), id_col.desc()).limit(limit + 1)
            ).mappings()
        ]
        more = len(rows) > limit
        rows = rows[:limit]
        public_ids = [row["id"] for row in rows if row.get("visibility") != "private"]
        provenance_map: dict = {}
        if public_ids:
            for prov in db.execute(
                sa.select(
                    entries.c.item_id,
                    sources.c.name,
                    sources.c.adapter_type,
                    entries.c.original_url,
                )
                .join(sources, sources.c.id == entries.c.source_id)
                .where(entries.c.item_id.in_(public_ids))
            ).mappings():
                provenance_map.setdefault(prov["item_id"], []).append(dict(prov))
        public_rows = [row for row in rows if row.get("visibility") != "private"]
        member_sets: dict = {}
        all_members: set = set()
        for row in public_rows:
            members = mapping.get(row["id"], (row["id"],))
            member_sets[row["id"]] = members
            all_members.update(members)
        sources_by_item: dict = {}
        published_by_item: dict = {}
        if all_members:
            for prov in db.execute(
                sa.select(entries.c.item_id, entries.c.source_id)
                .where(entries.c.item_id.in_(all_members))
                .distinct()
            ).mappings():
                sources_by_item.setdefault(prov["item_id"], set()).add(prov["source_id"])
            for pub in db.execute(
                sa.select(items.c.id, items.c.published_at).where(items.c.id.in_(all_members))
            ).mappings():
                published_by_item[pub["id"]] = pub["published_at"]
        for row in rows:
            row.setdefault("saved_note", "")
            if row["visibility"] == "private":
                private = (
                    db.execute(
                        sa.select(private_items.c.channel_name, private_items.c.original_url).where(
                            private_items.c.id == row["id"], visible(user_id)
                        )
                    )
                    .mappings()
                    .one()
                )
                row["sources"] = [
                    {
                        "name": private["channel_name"],
                        "original_url": private["original_url"],
                        "source_type": "telegram",
                    }
                ]
                row.update(
                    story_id=row["id"],
                    story_size=1,
                    story_source_count=1,
                    story_updated_at=row["published_at"],
                )
                continue
            row["sources"] = list(provenance_map.get(row["id"], []))
            for provenance in row["sources"]:
                provenance["source_type"] = source_type(
                    provenance.pop("adapter_type"), provenance["original_url"]
                )
            members = member_sets.get(row["id"], (row["id"],))
            source_ids: set = set()
            for member in members:
                source_ids.update(sources_by_item.get(member, ()))
            updated = [
                published_by_item[member]
                for member in members
                if published_by_item.get(member) is not None
            ]
            row.update(
                story_id=members[0],
                story_size=len(members),
                story_source_count=len(source_ids) or 1,
                story_updated_at=max(updated) if updated else row.get("published_at"),
            )
    return {
        "items": rows,
        "total": total,
        "next_cursor": publication_cursor(rows[-1]) if more else None,
    }


def item_detail(item_id, user_id) -> dict:
    with engine().connect() as db:
        row = db.execute(sa.select(items).where(items.c.id == item_id)).mappings().first()
        if not row:
            raise HTTPException(404, "item_not_found")
        result = dict(row)
        result.pop("search_vector", None)
        result["sources"] = [
            dict(r)
            for r in db.execute(
                sa.select(sources.c.name, sources.c.adapter_type, entries.c.original_url)
                .join(entries)
                .where(entries.c.item_id == item_id)
            ).mappings()
        ]
        for provenance in result["sources"]:
            provenance["source_type"] = source_type(
                provenance.pop("adapter_type"), provenance["original_url"]
            )
        prompt = effective(user_id, "summary", db)
        summary = (
            db.execute(
                sa.select(summaries)
                .where(
                    summaries.c.item_id == item_id,
                    summaries.c.prompt_version.in_(versions(user_id, "summary", db)),
                )
                .order_by(summaries.c.generated_at.desc())
                .limit(1)
            )
            .mappings()
            .first()
        )
        result["summary"] = dict(summary) if summary else None
        if summary:
            result["summary"]["stale"] = summary["input_hash"] != row["content_hash"] or summary[
                "prompt_version"
            ] != version_for("summary", prompt)
            result["summary"]["original_urls"] = sorted(
                {r["original_url"] for r in result["sources"]}
            )
        state = (
            db.execute(
                sa.select(states).where(states.c.item_id == item_id, states.c.user_id == user_id)
            )
            .mappings()
            .first()
        )
        result.update(
            read=bool(state and state["read"]),
            saved=bool(state and state["saved"]),
            saved_note=(state["note"] if state else "") or "",
        )
        return result


def set_state(item_id, user_id, values: dict) -> dict:
    values = dict(values)
    if "note" in values:
        values["note"] = (values["note"] or "").strip()[:4000]
    with engine().begin() as db:
        if not db.scalar(sa.select(items.c.id).where(items.c.id == item_id)):
            raise HTTPException(404, "item_not_found")
        stmt = insert(states).values(user_id=user_id, item_id=item_id, **values)
        row = (
            db.execute(
                stmt.on_conflict_do_update(
                    index_elements=[states.c.user_id, states.c.item_id], set_=values
                ).returning(states)
            )
            .mappings()
            .one()
        )
        return dict(row)


def dashboard(user_id, timezone: str = "UTC", period: str = "24h") -> dict:
    if period in {"24h", "7d", "30d"}:
        start, end = bounds(
            period, timezone, now(), window_timezone=profile_window_timezone(user_id)
        )
    else:
        start, end = bounds(period, timezone, now())
    with engine().connect() as db:
        return {
            "total": db.scalar(sa.select(sa.func.count()).select_from(items)),
            "new_today": db.scalar(
                sa.select(sa.func.count())
                .select_from(items)
                .where(
                    items.c.published_at >= (start or end - timedelta(hours=24)),
                    items.c.published_at < end,
                )
            ),
            "saved": db.scalar(
                sa.select(sa.func.count())
                .select_from(states)
                .where(states.c.user_id == user_id, states.c.saved.is_(True))
            ),
            "failed_sources": db.scalar(
                sa.select(sa.func.count())
                .select_from(sources)
                .where(
                    sources.c.enabled.is_(True), sources.c.health.not_in(["healthy", "unverified"])
                )
            ),
            "queued": db.scalar(
                sa.select(sa.func.count())
                .select_from(jobs)
                .where(jobs.c.status.in_(["queued", "running"]))
            ),
        }


def create_briefing(owner, start: datetime, end: datetime, connection=None) -> dict:
    # This first implementation is a source-linked digest; it never claims AI synthesis.
    if (
        start.tzinfo is None
        or end.tzinfo is None
        or end <= start
        or end - start > timedelta(days=31)
    ):
        raise HTTPException(422, "invalid_briefing_window")
    with engine().begin() if connection is None else nullcontext(connection) as db:
        selected = (
            db.execute(
                sa.select(items)
                .where(items.c.published_at >= start, items.c.published_at < end)
                .order_by(items.c.published_at.desc(), items.c.id)
                .limit(101)
            )
            .mappings()
            .all()
        )
        members = []
        for idx, item in enumerate(selected[:100], 1):
            links = (
                db.execute(sa.select(entries.c.original_url).where(entries.c.item_id == item["id"]))
                .scalars()
                .all()
            )
            if not links:
                continue
            members.append(
                {
                    "citation": str(idx),
                    "item_id": str(item["id"]),
                    "content_hash": item["content_hash"],
                    "title": item["title"],
                    "excerpt": item["text"][:600],
                    "urls": sorted(set(links)),
                }
            )
        body = {
            "kind": "source_digest",
            "items": members,
            "partial": len(selected) > 100,
            "coverage": "Reports published in the selected window; undated reports are excluded. "
            "Source outages and late arrivals "
            "may reduce coverage.",
        }
        result = (
            db.execute(
                briefings.insert()
                .values(
                    owner_id=owner,
                    title=f"Intelligence digest · {start.date()}",
                    window_start=start,
                    window_end=end,
                    created_at=now(),
                    body=body,
                )
                .returning(briefings)
            )
            .mappings()
            .one()
        )
        record(db, owner, "briefing.create", result["id"])
        return dict(result)


def briefing_list(owner) -> list[dict]:
    from lantern.services.briefing_refs import normalize_briefing_body

    with engine().connect() as db:
        rows = [
            dict(r)
            for r in db.execute(
                sa.select(briefings)
                .where(briefings.c.owner_id == owner)
                .order_by(briefings.c.created_at.desc())
                .limit(50)
            ).mappings()
        ]
    for row in rows:
        body = dict(row["body"])
        row["body"] = normalize_briefing_body(body)
    return rows


def get_briefing(identity, owner) -> dict:
    with engine().connect() as db:
        row = (
            db.execute(
                sa.select(briefings).where(
                    briefings.c.id == identity, briefings.c.owner_id == owner
                )
            )
            .mappings()
            .first()
        )
        if not row:
            raise HTTPException(404, "briefing_not_found")
        from lantern.services.briefing_refs import normalize_briefing_body

        value = dict(row)
        body = dict(value["body"])
        value["body"] = normalize_briefing_body(body)
        return value


def delete_briefing(identity, owner) -> None:
    with engine().begin() as db:
        deleted = db.execute(
            briefings.delete().where(briefings.c.id == identity, briefings.c.owner_id == owner)
        ).rowcount
        if not deleted:
            raise HTTPException(404, "briefing_not_found")
        record(db, owner, "briefing.delete", identity)
