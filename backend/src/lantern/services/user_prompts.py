"""Per-account prompt text. A missing row means the built-in wording."""

import sqlalchemy as sa
from fastapi import HTTPException
from sqlalchemy.dialects.postgresql import insert

from lantern.ai.guard import prompt_is_visible
from lantern.ai.prompts import PROMPTS, accepted_versions
from lantern.db import engine
from lantern.db.schema import audit, now, user_ai_prompts


def _stored(db, user_id, key: str) -> str | None:
    return db.scalar(
        sa.select(user_ai_prompts.c.body).where(
            user_ai_prompts.c.user_id == user_id, user_ai_prompts.c.prompt_key == key
        )
    )


def effective(user_id, key: str, connection=None) -> str:
    if key not in PROMPTS:
        raise HTTPException(404, "unknown_prompt")
    if connection is None:
        with engine().connect() as db:
            stored = _stored(db, user_id, key)
    else:
        stored = _stored(connection, user_id, key)
    return stored if stored is not None else PROMPTS[key]["body"]


def versions(user_id, key: str, connection=None) -> set[str]:
    return accepted_versions(key, effective(user_id, key, connection))


def listing(user_id) -> dict:
    with engine().connect() as db:
        stored = {
            row.prompt_key: row.body
            for row in db.execute(
                sa.select(user_ai_prompts.c.prompt_key, user_ai_prompts.c.body).where(
                    user_ai_prompts.c.user_id == user_id
                )
            )
        }
    return {
        "prompts": [
            {
                "key": key,
                "label": spec["label"],
                "description": spec["description"],
                "body": stored.get(key, spec["body"]),
                "default_body": spec["body"],
                "customized": key in stored and stored[key] != spec["body"],
            }
            for key, spec in PROMPTS.items()
        ]
    }


def _one(user_id, key: str) -> dict:
    return next(item for item in listing(user_id)["prompts"] if item["key"] == key)


def save(user_id, key: str, body: str) -> dict:
    if key not in PROMPTS:
        raise HTTPException(404, "unknown_prompt")
    if not body.strip() or not prompt_is_visible(body):
        raise HTTPException(422, "invalid_prompt")
    with engine().begin() as db:
        if body == PROMPTS[key]["body"]:
            db.execute(
                user_ai_prompts.delete().where(
                    user_ai_prompts.c.user_id == user_id, user_ai_prompts.c.prompt_key == key
                )
            )
            action = "ai.prompt.reset"
        else:
            db.execute(
                insert(user_ai_prompts)
                .values(user_id=user_id, prompt_key=key, body=body)
                .on_conflict_do_update(
                    index_elements=[user_ai_prompts.c.user_id, user_ai_prompts.c.prompt_key],
                    set_={"body": body},
                )
            )
            action = "ai.prompt.update"
        db.execute(
            audit.insert().values(actor_id=user_id, action=action, target_id=key, created_at=now())
        )
    return _one(user_id, key)


def reset(user_id, key: str) -> dict:
    if key not in PROMPTS:
        raise HTTPException(404, "unknown_prompt")
    with engine().begin() as db:
        db.execute(
            user_ai_prompts.delete().where(
                user_ai_prompts.c.user_id == user_id, user_ai_prompts.c.prompt_key == key
            )
        )
        db.execute(
            audit.insert().values(
                actor_id=user_id, action="ai.prompt.reset", target_id=key, created_at=now()
            )
        )
    return _one(user_id, key)
