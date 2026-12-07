"""Personal story grouping overrides (solo and merge-with)."""

from __future__ import annotations

from uuid import UUID

import sqlalchemy as sa
from fastapi import HTTPException
from sqlalchemy.dialects.postgresql import insert

from lantern.db import engine
from lantern.db.schema import items, now, user_story_merges, user_story_solo
from lantern.services.reader import record


def mark_solo(user_id: UUID, item_id: UUID) -> None:
    with engine().begin() as db:
        if not db.scalar(sa.select(items.c.id).where(items.c.id == item_id)):
            raise HTTPException(404, "item_not_found")
        db.execute(
            user_story_merges.delete().where(
                user_story_merges.c.user_id == user_id,
                user_story_merges.c.item_id == item_id,
            )
        )
        db.execute(
            insert(user_story_solo)
            .values(user_id=user_id, item_id=item_id, created_at=now())
            .on_conflict_do_nothing()
        )
        record(db, user_id, "story.solo", str(item_id))


def merge_with(user_id: UUID, item_id: UUID, anchor_item_id: UUID) -> None:
    if item_id == anchor_item_id:
        raise HTTPException(422, "distinct_posts_required")
    with engine().begin() as db:
        ids = [item_id, anchor_item_id]
        if db.scalar(sa.select(sa.func.count()).select_from(items).where(items.c.id.in_(ids))) != 2:
            raise HTTPException(404, "item_not_found")
        db.execute(
            user_story_solo.delete().where(
                user_story_solo.c.user_id == user_id, user_story_solo.c.item_id == item_id
            )
        )
        db.execute(
            insert(user_story_merges)
            .values(
                user_id=user_id,
                item_id=item_id,
                anchor_item_id=anchor_item_id,
                created_at=now(),
            )
            .on_conflict_do_update(
                index_elements=[user_story_merges.c.user_id, user_story_merges.c.item_id],
                set_={"anchor_item_id": anchor_item_id, "created_at": now()},
            )
        )
        record(db, user_id, "story.merge", str(item_id))


def undo(user_id: UUID, item_id: UUID) -> None:
    with engine().begin() as db:
        db.execute(
            user_story_solo.delete().where(
                user_story_solo.c.user_id == user_id, user_story_solo.c.item_id == item_id
            )
        )
        db.execute(
            user_story_merges.delete().where(
                user_story_merges.c.user_id == user_id, user_story_merges.c.item_id == item_id
            )
        )
        record(db, user_id, "story.undo", str(item_id))
