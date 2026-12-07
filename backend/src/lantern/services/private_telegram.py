"""Private storage: no public source/item joins, summaries, grouping or exports."""

import uuid

import sqlalchemy as sa
from fastapi import HTTPException
from sqlalchemy.dialects.postgresql import insert

from lantern.db import engine
from lantern.db.news_time import publication_cursor, publication_order
from lantern.db.schema import now, users
from lantern.db.schema import private_connections as connections
from lantern.db.schema import private_items as posts
from lantern.domain.content import clean_text, fingerprint, public_url
from lantern.domain.windows import bounds


def connection(owner) -> dict:
    with engine().connect() as db:
        row = (
            db.execute(sa.select(connections).where(connections.c.owner_id == owner))
            .mappings()
            .first()
        )
    return (
        dict(row)
        if row
        else {
            "enabled": False,
            "status": "setup_required",
            "allowed_channels": [],
            "safe_error_code": None,
            "last_check_at": None,
        }
    )


def toggle(owner, enabled: bool) -> dict:
    with engine().begin() as db:
        row = (
            db.execute(
                sa.select(connections).where(connections.c.owner_id == owner).with_for_update()
            )
            .mappings()
            .first()
        )
        if not row or row["status"] in {
            "setup_required",
            "revoked",
            "auth_required",
            "access_revoked",
        }:
            raise HTTPException(409, "private_telegram_setup_required")
        db.execute(
            connections.update()
            .where(connections.c.owner_id == owner)
            .values(enabled=enabled, status="ready" if enabled else "paused")
        )
    return connection(owner)


def visible(owner):
    allowed = sa.select(
        sa.func.jsonb_array_elements(connections.c.allowed_channels).op("->>")("id")
    ).where(
        connections.c.owner_id == owner,
        connections.c.status.not_in(["revoked", "auth_required", "access_revoked"]),
    )
    return sa.and_(posts.c.owner_id == owner, sa.cast(posts.c.channel_id, sa.Text).in_(allowed))


def detail(owner, identity) -> dict:
    with engine().connect() as db:
        row = (
            db.execute(sa.select(posts).where(posts.c.id == identity, visible(owner)))
            .mappings()
            .first()
        )
        if not row:
            raise HTTPException(404, "item_not_found")
    data = dict(row)
    data["saved_note"] = data.pop("saved_note", "") or ""
    return data


def state(owner, identity, values) -> dict:
    mapped = dict(values)
    if "note" in mapped:
        mapped["saved_note"] = mapped.pop("note")
    with engine().begin() as db:
        row = (
            db.execute(
                posts.update()
                .where(posts.c.id == identity, visible(owner))
                .values(**mapped)
                .returning(
                    posts.c.id,
                    posts.c.read,
                    posts.c.saved,
                    posts.c.saved_note,
                )
            )
            .mappings()
            .first()
        )
        if not row:
            raise HTTPException(404, "item_not_found")
        data = dict(row)
        data["saved_note"] = data.get("saved_note") or ""
        data["note"] = data["saved_note"]
        return data


def list_posts(owner, q="", period="all", timezone="UTC", cursor=None, limit=50):
    stmt = sa.select(
        posts.c.id,
        posts.c.channel_name,
        posts.c.title,
        sa.func.left(posts.c.text, 240).label("excerpt"),
        posts.c.original_url,
        posts.c.first_seen_at,
        posts.c.published_at,
        posts.c.read,
        posts.c.saved,
    ).where(visible(owner))
    if period in {"24h", "7d", "30d"}:
        from lantern.services.accounts import profile_window_timezone

        start, end = bounds(period, timezone, now(), window_timezone=profile_window_timezone(owner))
    else:
        start, end = bounds(period, timezone, now())
    if start:
        stmt = stmt.where(posts.c.published_at >= start, posts.c.published_at < end)
    if q:
        stmt = stmt.where(
            sa.or_(posts.c.title.ilike("%" + q + "%"), posts.c.text.ilike("%" + q + "%"))
        )
    if cursor:
        from datetime import datetime

        try:
            stamp, identity = cursor.split("|", 1)
            date = datetime.fromisoformat(stamp)
            if date.tzinfo is None:
                raise ValueError()
            stmt = stmt.where(
                sa.tuple_(publication_order(posts.c.published_at), posts.c.id)
                < sa.tuple_(sa.literal(date), sa.literal(uuid.UUID(identity)))
            )
        except ValueError:
            raise HTTPException(422, "invalid_cursor") from None
    with engine().connect() as db:
        rows = [
            dict(r)
            for r in db.execute(
                stmt.order_by(
                    publication_order(posts.c.published_at).desc(), posts.c.id.desc()
                ).limit(limit + 1)
            ).mappings()
        ]
    more = len(rows) > limit
    rows = rows[:limit]
    return {
        "items": rows,
        "next_cursor": publication_cursor(rows[-1]) if more else None,
    }


def commit_batch(owner, channel_id, channel_name, messages, checkpoint):
    """Worker fence: pausing/removing a channel blocks an in-flight commit."""
    with engine().begin() as db:
        active_owner = db.scalar(
            sa.select(users.c.id)
            .where(users.c.id == owner, users.c.disabled.is_(False))
            .with_for_update(read=True)
        )
        if active_owner is None:
            return
        config = (
            db.execute(
                sa.select(connections).where(connections.c.owner_id == owner).with_for_update()
            )
            .mappings()
            .first()
        )
        if (
            not config
            or not config["enabled"]
            or channel_id not in {c["id"] for c in config["allowed_channels"]}
        ):
            return
        for message in messages:
            url = public_url(message["original_url"])
            if not url.startswith(("https://t.me/", "https://telegram.me/")):
                raise ValueError("private_original_url_required")
            text = clean_text(message["text"])
            if not text:
                continue
            title = text.splitlines()[0][:180]
            values = dict(
                owner_id=owner,
                channel_id=channel_id,
                channel_name=clean_text(channel_name, 100),
                message_id=message["id"],
                original_url=url,
                title=title,
                text=text,
                content_hash=fingerprint(title, text),
                published_at=message["published_at"],
                first_seen_at=now(),
            )
            db.execute(
                insert(posts)
                .values(**values)
                .on_conflict_do_update(
                    index_elements=[posts.c.owner_id, posts.c.channel_id, posts.c.message_id],
                    set_={
                        k: values[k]
                        for k in (
                            "channel_name",
                            "original_url",
                            "title",
                            "text",
                            "content_hash",
                            "published_at",
                        )
                    },
                )
            )
        checkpoints = {
            **config["checkpoints"],
            str(channel_id): max(checkpoint, int(config["checkpoints"].get(str(channel_id), 0))),
        }
        db.execute(
            connections.update()
            .where(connections.c.owner_id == owner)
            .values(
                checkpoints=checkpoints, status="healthy", safe_error_code=None, last_check_at=now()
            )
        )
