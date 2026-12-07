"""Persist revision-bound suggestions while preserving all publisher records."""

import uuid
from datetime import timedelta

import sqlalchemy as sa
from fastapi import HTTPException
from sqlalchemy.dialects.postgresql import insert

from lantern.ai.prompts import accepted_versions, version_for
from lantern.ai.relationships import classify
from lantern.db import engine
from lantern.db.schema import (
    app_settings,
    items,
    jobs,
    now,
    relationships,
    user_story_merges,
    user_story_solo,
)
from lantern.jobs.cancellation import should_abort_job
from lantern.services.ai_config import selection
from lantern.services.reader import record
from lantern.services.user_prompts import effective

DEFAULT = {"mode": "llm", "decision_model": "multilingual", "automatic": False}


def configuration() -> dict:
    with engine().connect() as db:
        return {
            **DEFAULT,
            **(
                db.scalar(sa.select(app_settings.c.value).where(app_settings.c.key == "story_ai"))
                or {}
            ),
        }


def configure(value: dict, actor) -> dict:
    value = {**value, "owner_id": str(actor)}
    with engine().begin() as db:
        db.execute(
            insert(app_settings)
            .values(key="story_ai", value=value)
            .on_conflict_do_update(index_elements=[app_settings.c.key], set_={"value": value})
        )
        record(db, actor, "ai.story_config", value["mode"])
    return value


def enqueue(actor, item_id=None) -> dict:
    with engine().begin() as db:
        # Serialize submissions so each owner/target has at most one active job.
        from lantern.db.schema import users

        db.execute(sa.select(users.c.id).where(users.c.id == actor).with_for_update())
        active = (
            db.execute(
                sa.select(jobs).where(
                    jobs.c.kind == "relationships",
                    jobs.c.owner_id == actor,
                    jobs.c.item_id == item_id,
                    jobs.c.status.in_(["queued", "running"]),
                )
            )
            .mappings()
            .first()
        )
        if active:
            return dict(active)
        if item_id and not db.scalar(sa.select(items.c.id).where(items.c.id == item_id)):
            raise HTTPException(404, "item_not_found")
        recent = db.scalar(
            sa.select(sa.func.count())
            .select_from(jobs)
            .where(
                jobs.c.kind == "relationships",
                jobs.c.owner_id == actor,
                jobs.c.run_after > now() - timedelta(minutes=15),
            )
        )
        if (recent or 0) >= 10:
            raise HTTPException(429, "classification_quota")
        row = (
            db.execute(
                jobs.insert()
                .values(
                    kind="relationships",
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
        return dict(row)


def candidates(item: dict) -> list[dict]:
    # Cheap lexical shortlist, bounded to three comparisons per post. This is candidate
    # retrieval only; shared words never establish that reports cover the same event.
    with engine().connect() as db:
        query = sa.func.plainto_tsquery("simple", item["title"])
        rank = sa.func.ts_rank_cd(items.c.search_vector, query)
        return [
            dict(r)
            for r in db.execute(
                sa.select(items)
                .where(
                    items.c.id != item["id"],
                    items.c.first_seen_at >= item["first_seen_at"] - timedelta(days=7),
                    items.c.first_seen_at <= item["first_seen_at"] + timedelta(days=7),
                )
                .order_by(rank.desc(), items.c.first_seen_at.desc())
                .limit(3)
            ).mappings()
        ]


def process(job: dict, lock_job) -> None:
    config, selected = configuration(), selection()
    prompt = effective(job["owner_id"], "relationship")
    allowed_versions = accepted_versions("relationship", prompt)
    with engine().connect() as db:
        stmt = sa.select(items).order_by(items.c.first_seen_at.desc()).limit(1)
        if job["item_id"]:
            stmt = stmt.where(items.c.id == job["item_id"])
        target = db.execute(stmt).mappings().first()
    compared = 0
    if target:
        for candidate in candidates(dict(target)):
            left, right = sorted([dict(target), candidate], key=lambda row: str(row["id"]))
            with engine().connect() as db:
                old = (
                    db.execute(
                        sa.select(relationships).where(
                            relationships.c.owner_id == job["owner_id"],
                            relationships.c.left_id == left["id"],
                            relationships.c.right_id == right["id"],
                        )
                    )
                    .mappings()
                    .first()
                )
                if old and (
                    old["manual"]
                    or (
                        old["left_hash"] == left["content_hash"]
                        and old["right_hash"] == right["content_hash"]
                        and old["prompt_version"] in allowed_versions
                        and old["method"]
                        == ("laya" if config["mode"] == "decision" else selected["provider"])
                        and old["model_id"]
                        == (
                            config["decision_model"]
                            if config["mode"] == "decision"
                            else selected["model"]
                        )
                    )
                ):
                    continue
            result = classify(
                left, right, config, selected, prompt, cancel_check=lambda: should_abort_job(job)
            )
            # A reported confidence is not a calibrated probability. Conservative
            # threshold plus explicit user opt-in; corrections always take priority.
            if result["relationship"] == "same_event" and result["confidence"] < 0.9:
                result["relationship"] = "uncertain"
            with engine().begin() as db:
                if not lock_job(db, job):
                    return
                current = db.execute(
                    sa.select(items.c.id, items.c.content_hash).where(
                        items.c.id.in_([left["id"], right["id"]])
                    )
                ).all()
                if {row.id: row.content_hash for row in current} != {
                    left["id"]: left["content_hash"],
                    right["id"]: right["content_hash"],
                }:
                    continue
                values = dict(
                    owner_id=job["owner_id"],
                    left_id=left["id"],
                    right_id=right["id"],
                    left_hash=left["content_hash"],
                    right_hash=right["content_hash"],
                    **result,
                    prompt_version=version_for("relationship", prompt),
                    generated_at=now(),
                    manual=False,
                )
                db.execute(
                    insert(relationships)
                    .values(**values)
                    .on_conflict_do_update(
                        index_elements=[
                            relationships.c.owner_id,
                            relationships.c.left_id,
                            relationships.c.right_id,
                        ],
                        set_=values,
                        where=relationships.c.manual.is_(False),
                    )
                )
                compared += 1
                db.execute(
                    jobs.update()
                    .where(jobs.c.id == job["id"])
                    .values(lease_expires_at=now() + timedelta(seconds=180))
                )
    with engine().begin() as db:
        if lock_job(db, job):
            db.execute(
                jobs.update()
                .where(jobs.c.id == job["id"])
                .values(status="succeeded", finished_at=now(), result={"comparisons": compared})
            )


def list_relations(owner, item_id=None) -> list[dict]:
    left, right = items.alias("left"), items.alias("right")
    stmt = (
        sa.select(
            relationships, left.c.title.label("left_title"), right.c.title.label("right_title")
        )
        .join(left, left.c.id == relationships.c.left_id)
        .join(right, right.c.id == relationships.c.right_id)
        .where(
            relationships.c.owner_id == owner,
            sa.or_(
                relationships.c.manual.is_(True),
                sa.and_(
                    relationships.c.left_hash == left.c.content_hash,
                    relationships.c.right_hash == right.c.content_hash,
                ),
            ),
        )
    )
    if item_id:
        stmt = stmt.where(
            sa.or_(relationships.c.left_id == item_id, relationships.c.right_id == item_id)
        )
    with engine().connect() as db:
        return [
            dict(r)
            for r in db.execute(
                stmt.order_by(relationships.c.generated_at.desc()).limit(500)
            ).mappings()
        ]


def correct(owner, left_id, right_id, relationship: str) -> dict:
    if left_id == right_id:
        raise HTTPException(422, "distinct_posts_required")
    ids = sorted([left_id, right_id], key=str)
    with engine().begin() as db:
        rows = (
            db.execute(sa.select(items).where(items.c.id.in_(ids)).order_by(items.c.id))
            .mappings()
            .all()
        )
        if len(rows) != 2:
            raise HTTPException(404, "item_not_found")
        values = dict(
            owner_id=owner,
            left_id=ids[0],
            right_id=ids[1],
            left_hash=rows[0]["content_hash"],
            right_hash=rows[1]["content_hash"],
            relationship=relationship,
            confidence=1.0,
            method="manual",
            model_id="",
            prompt_version="manual",
            generated_at=now(),
            manual=True,
        )
        row = (
            db.execute(
                insert(relationships)
                .values(**values)
                .on_conflict_do_update(
                    index_elements=[
                        relationships.c.owner_id,
                        relationships.c.left_id,
                        relationships.c.right_id,
                    ],
                    set_=values,
                )
                .returning(relationships)
            )
            .mappings()
            .one()
        )
        record(db, owner, "story.correct", row["id"])
        return dict(row)


def groups(owner) -> dict:
    """Global revision-valid groups, independent of feed pagination and filters."""
    left, right = items.alias("group_left"), items.alias("group_right")
    with engine().connect() as db:
        edges = db.execute(
            sa.select(relationships.c.left_id, relationships.c.right_id)
            .join(left, left.c.id == relationships.c.left_id)
            .join(right, right.c.id == relationships.c.right_id)
            .where(
                relationships.c.owner_id == owner,
                relationships.c.relationship == "same_event",
                sa.or_(
                    relationships.c.manual.is_(True),
                    sa.and_(
                        relationships.c.left_hash == left.c.content_hash,
                        relationships.c.right_hash == right.c.content_hash,
                    ),
                ),
            )
        ).all()
    matches = {frozenset((a, b)) for a, b in edges}
    clusters: list[list] = []
    for identity in sorted({identity for pair in edges for identity in pair}, key=str):
        group = next(
            (g for g in clusters if all(frozenset((identity, member)) in matches for member in g)),
            None,
        )
        if group is None:
            clusters.append([identity])
        else:
            group.append(identity)
    mapping = {identity: tuple(group) for group in clusters for identity in group}
    with engine().connect() as db:
        solo = {
            row["item_id"]
            for row in db.execute(
                sa.select(user_story_solo.c.item_id).where(user_story_solo.c.user_id == owner)
            ).mappings()
        }
        merges = {
            row["item_id"]: row["anchor_item_id"]
            for row in db.execute(
                sa.select(user_story_merges).where(user_story_merges.c.user_id == owner)
            ).mappings()
        }

    def resolve_anchor(item_id, anchor):
        seen = {item_id}
        current = anchor
        while current in merges:
            if current in seen:
                break
            seen.add(current)
            current = merges[current]
        return current

    for item_id in solo:
        prior = list(mapping.get(item_id, (item_id,)))
        mapping[item_id] = (item_id,)
        for member in prior:
            if member == item_id:
                continue
            remaining = tuple(m for m in mapping.get(member, (member,)) if m != item_id)
            mapping[member] = remaining if len(remaining) > 1 else (member,)

    def peel(item_id):
        item_group = mapping.get(item_id, (item_id,))
        for member in item_group:
            if member == item_id:
                continue
            remaining = tuple(m for m in mapping.get(member, (member,)) if m != item_id)
            mapping[member] = remaining if len(remaining) > 1 else (member,)

    for item_id in merges:
        peel(item_id)

    for item_id in sorted(merges, key=str):
        terminal = resolve_anchor(item_id, merges[item_id])
        anchor_group = mapping.get(terminal, (terminal,))
        target = tuple(dict.fromkeys((*anchor_group, item_id)))
        for member in target:
            mapping[member] = target
    return mapping
