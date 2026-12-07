from contextlib import nullcontext

import sqlalchemy as sa
from fastapi import HTTPException
from sqlalchemy.dialects.postgresql import insert

from lantern.ai.registry import models
from lantern.config import settings
from lantern.db import engine
from lantern.db.schema import app_settings, audit, now


def selection(connection=None) -> dict:
    with engine().connect() if connection is None else nullcontext(connection) as db:
        value = db.scalar(sa.select(app_settings.c.value).where(app_settings.c.key == "active_ai"))
    cfg = settings()
    return value or {"provider": cfg.ai_provider, "model": cfg.ai_model}


def select(provider: str, model: str, actor=None) -> dict:
    if provider != "disabled":
        available = models(provider)
        if available["status"] != "available" or model not in available["models"]:
            raise HTTPException(409, "local_model_unavailable")
    value = {"provider": provider, "model": model if provider != "disabled" else ""}
    with engine().begin() as db:
        db.execute(
            audit.insert().values(
                actor_id=actor, action="ai.selection", target_id=provider, created_at=now()
            )
        )
        db.execute(
            insert(app_settings)
            .values(key="active_ai", value=value)
            .on_conflict_do_update(index_elements=[app_settings.c.key], set_={"value": value})
        )
    return value
