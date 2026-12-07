"""Personal stream projection; private rows never become public source records."""

import uuid

import sqlalchemy as sa
from fastapi import HTTPException

from lantern.db import engine
from lantern.db.schema import now, private_items
from lantern.domain.windows import bounds
from lantern.services import private_telegram, reader


def list_items(
    owner,
    q="",
    source=None,
    saved=False,
    unread=False,
    cursor=None,
    limit=50,
    source_kind="",
    period="all",
    timezone="UTC",
    grouped=False,
    story=None,
    first_seen_after=None,
    first_seen_before=None,
    collection_id=None,
):
    channel = None
    if source and str(source).startswith("private:"):
        try:
            channel = int(str(source).split(":", 1)[1])
            if channel <= 0 or channel > 2**63 - 1:
                raise ValueError()
        except ValueError:
            raise HTTPException(422, "invalid_source") from None
        source = None
    elif source:
        try:
            source = uuid.UUID(str(source))
        except ValueError:
            raise HTTPException(422, "invalid_source") from None
    return reader.list_items(
        owner,
        q,
        source,
        saved,
        unread,
        cursor,
        limit,
        source_kind,
        period,
        timezone,
        grouped,
        story,
        include_private=True,
        private_channel=channel,
        first_seen_after=first_seen_after,
        first_seen_before=first_seen_before,
        collection_id=collection_id,
    )


def item_detail(identity, owner):
    try:
        return reader.item_detail(identity, owner)
    except HTTPException as exc:
        if exc.status_code != 404:
            raise
    row = private_telegram.detail(owner, identity)
    return {
        **row,
        "visibility": "private",
        "summary": None,
        "sources": [
            {
                "name": row["channel_name"],
                "original_url": row["original_url"],
                "source_type": "telegram",
            }
        ],
    }


def set_state(identity, owner, values):
    try:
        return reader.set_state(identity, owner, values)
    except HTTPException as exc:
        if exc.status_code != 404:
            raise
    return private_telegram.state(owner, identity, values)


def dashboard(owner, timezone="UTC", period="today"):
    result = reader.dashboard(owner, timezone, period)
    start, end = bounds(period, timezone, now())
    with engine().connect() as db:
        base = (
            sa.select(sa.func.count())
            .select_from(private_items)
            .where(private_telegram.visible(owner))
        )
        result["total"] += db.scalar(base) or 0
        result["new_today"] += (
            db.scalar(
                base.where(
                    private_items.c.published_at >= start, private_items.c.published_at < end
                )
            )
            or 0
        )
        result["saved"] += db.scalar(base.where(private_items.c.saved.is_(True))) or 0
    return result
