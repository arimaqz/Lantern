"""Account administration and the profile that belongs to one user."""

import re
import secrets
import uuid
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import sqlalchemy as sa
from fastapi import HTTPException
from sqlalchemy.dialects.postgresql import insert

from lantern.db import engine
from lantern.db.schema import (
    audit,
    briefing_schedules,
    briefings,
    jobs,
    now,
    previews,
    private_connections,
    private_items,
    relationships,
    sessions,
    states,
    user_profiles,
    users,
)
from lantern.security.auth import hasher

USERNAME = re.compile(r"^[a-z0-9][a-z0-9._-]{0,63}$")
LOCAL_USERNAME = "local"


def normalize_username(value: str) -> str:
    name = value.strip().lower()
    if not USERNAME.fullmatch(name):
        raise HTTPException(422, "invalid_username")
    return name


def normalize_display_name(value: str) -> str:
    name = " ".join(value.split())
    if not name or len(name) > 80 or any(char in name for char in "\n\r\t"):
        raise HTTPException(422, "invalid_display_name")
    return name


def normalize_timezone(value: str) -> str:
    try:
        ZoneInfo(value)
    except (ZoneInfoNotFoundError, ValueError):
        raise HTTPException(422, "invalid_timezone") from None
    return value


def _password(value: str) -> str:
    if len(value) < 14 or value != value.strip() or any(char in value for char in "\n\r"):
        raise HTTPException(422, "invalid_password")
    return hasher.hash(value)


def ensure_profile(db, user_id, username: str) -> None:
    db.execute(
        insert(user_profiles)
        .values(user_id=user_id, display_name=username)
        .on_conflict_do_nothing(index_elements=[user_profiles.c.user_id])
    )


def _account(db, user_id):
    row = (
        db.execute(
            sa.select(users, user_profiles)
            .join(user_profiles, user_profiles.c.user_id == users.c.id)
            .where(users.c.id == user_id)
        )
        .mappings()
        .first()
    )
    if not row:
        raise HTTPException(404, "user_not_found")
    return _public(row)


def _public(row) -> dict:
    return {
        "id": str(row["id"]),
        "username": row["username"],
        "role": row["role"],
        "disabled": row["disabled"],
        "profile": {
            "display_name": row["display_name"],
            "timezone": row["timezone"],
            "window_timezone": row["window_timezone"],
            "theme": row["theme"],
            "density": row["density"],
            "columns": row["feed_columns"],
            "group_stories": row["group_stories"],
        },
    }


def is_local_owner(db, user_id, username: str) -> bool:
    if username == LOCAL_USERNAME:
        return True
    admin_ids = db.scalars(
        sa.select(users.c.id).where(users.c.role == "admin", users.c.disabled.is_(False))
    ).all()
    return len(admin_ids) == 1 and admin_ids[0] == user_id


def open_local_session() -> tuple[str, str, dict]:
    """Open the single workspace owner. A generated password is never stored or returned."""
    from lantern.config import settings
    from lantern.security.auth import persist_session

    if not settings().local_only:
        raise HTTPException(404, "not_found")
    with engine().begin() as db:
        row = (
            db.execute(sa.select(users).where(users.c.username == LOCAL_USERNAME))
            .mappings()
            .first()
        )
        if row:
            user_id = row["id"]
            username = LOCAL_USERNAME
            db.execute(
                users.update().where(users.c.id == user_id).values(role="admin", disabled=False)
            )
        else:
            admins = (
                db.execute(
                    sa.select(users)
                    .where(users.c.role == "admin", users.c.disabled.is_(False))
                    .order_by(users.c.username)
                )
                .mappings()
                .all()
            )
            if len(admins) > 1:
                raise HTTPException(409, "multiple_accounts")
            if len(admins) == 1:
                user_id = admins[0]["id"]
                username = admins[0]["username"]
            else:
                user_id = uuid.uuid4()
                username = LOCAL_USERNAME
                db.execute(
                    users.insert().values(
                        id=user_id,
                        username=username,
                        password_hash=hasher.hash(secrets.token_urlsafe(32)),
                        role="admin",
                        disabled=False,
                    )
                )
                db.execute(user_profiles.insert().values(user_id=user_id, display_name="Local"))
        from lantern.security.auth import AUTH_LOCAL_ONLY

        token, csrf = persist_session(db, user_id, username, "local_session", AUTH_LOCAL_ONLY)
        account = _account(db, user_id)
    account["local_only"] = True
    return token, csrf, account


def profile_window_timezone(user_id) -> str:
    with engine().connect() as db:
        value = db.scalar(
            sa.select(user_profiles.c.window_timezone).where(user_profiles.c.user_id == user_id)
        )
    return value or "UTC"


def own_account(user_id) -> dict:
    with engine().begin() as db:
        username = db.scalar(sa.select(users.c.username).where(users.c.id == user_id))
        ensure_profile(db, user_id, username or "user")
        return _account(db, user_id)


def list_accounts() -> list[dict]:
    with engine().begin() as db:
        missing = db.execute(
            sa.select(users.c.id, users.c.username)
            .outerjoin(user_profiles, user_profiles.c.user_id == users.c.id)
            .where(user_profiles.c.user_id.is_(None))
        ).all()
        for user_id, username in missing:
            ensure_profile(db, user_id, username)
        rows = (
            db.execute(
                sa.select(users, user_profiles)
                .join(user_profiles, user_profiles.c.user_id == users.c.id)
                .order_by(users.c.username)
            )
            .mappings()
            .all()
        )
    return [_public(row) for row in rows]


def _profile_values(data: dict, *, include_theme: bool) -> dict:
    values = {}
    if "display_name" in data and data["display_name"] is not None:
        values["display_name"] = normalize_display_name(data["display_name"])
    if "timezone" in data and data["timezone"] is not None:
        values["timezone"] = normalize_timezone(data["timezone"])
    if "window_timezone" in data and data["window_timezone"] is not None:
        values["window_timezone"] = normalize_timezone(data["window_timezone"])
    personal: tuple[str, ...] = ("density", "group_stories")
    if include_theme:
        personal = ("theme",) + personal
    for key in personal:
        if data.get(key) is not None:
            values[key] = data[key]
    if data.get("columns") is not None:
        values["feed_columns"] = data["columns"]
    return values


def update_own_profile(user_id, data: dict) -> dict:
    values = _profile_values(data, include_theme=True)
    with engine().begin() as db:
        username = db.scalar(sa.select(users.c.username).where(users.c.id == user_id))
        ensure_profile(db, user_id, username or "user")
        if values:
            db.execute(
                user_profiles.update().where(user_profiles.c.user_id == user_id).values(**values)
            )
        return _account(db, user_id)


def _enabled_admins(db, exclude) -> int:
    return (
        db.scalar(
            sa.select(sa.func.count())
            .select_from(users)
            .where(users.c.role == "admin", users.c.disabled.is_(False), users.c.id != exclude)
        )
        or 0
    )


def create_account(actor_id, data: dict) -> dict:
    username = normalize_username(data["username"])
    if username == LOCAL_USERNAME:
        raise HTTPException(422, "reserved_username")
    display_name = normalize_display_name(data.get("display_name") or username)
    password_hash = _password(data["password"])
    with engine().begin() as db:
        if db.scalar(sa.select(users.c.id).where(users.c.username == username)):
            raise HTTPException(409, "username_taken")
        user_id = uuid.uuid4()
        db.execute(
            users.insert().values(
                id=user_id,
                username=username,
                password_hash=password_hash,
                role=data["role"],
                disabled=False,
            )
        )
        profile = _profile_values(data, include_theme=False)
        profile["display_name"] = display_name
        db.execute(user_profiles.insert().values(user_id=user_id, **profile))
        db.execute(
            audit.insert().values(
                actor_id=actor_id,
                action="user_created",
                target_id=str(user_id),
                created_at=now(),
            )
        )
        return _account(db, user_id)


def update_account(actor_id, actor_session, user_id, data: dict) -> dict:
    with engine().begin() as db:
        row = (
            db.execute(sa.select(users).where(users.c.id == user_id).with_for_update())
            .mappings()
            .first()
        )
        if not row:
            raise HTTPException(404, "user_not_found")
        username = normalize_username(data["username"]) if data.get("username") else row["username"]
        if username == LOCAL_USERNAME and row["username"] != LOCAL_USERNAME:
            raise HTTPException(422, "reserved_username")
        role = data["role"] if data.get("role") else row["role"]
        disabled = row["disabled"] if data.get("disabled") is None else data["disabled"]
        if username != row["username"] and db.scalar(
            sa.select(users.c.id).where(users.c.username == username, users.c.id != user_id)
        ):
            raise HTTPException(409, "username_taken")
        losing_admin = (
            row["role"] == "admin" and not row["disabled"] and (role != "admin" or disabled)
        )
        if losing_admin and _enabled_admins(db, user_id) < 1:
            raise HTTPException(409, "last_admin")
        if user_id == actor_id and (disabled or role != "admin"):
            raise HTTPException(409, "cannot_change_own_access")
        values = {"username": username, "role": role, "disabled": disabled}
        if data.get("password"):
            values["password_hash"] = _password(data["password"])
        db.execute(users.update().where(users.c.id == user_id).values(**values))
        ensure_profile(db, user_id, username)
        profile = _profile_values(data, include_theme=False)
        if profile:
            db.execute(
                user_profiles.update().where(user_profiles.c.user_id == user_id).values(**profile)
            )
        if data.get("password") or disabled:
            stale = sessions.delete().where(sessions.c.user_id == user_id)
            if user_id == actor_id:
                stale = stale.where(sessions.c.id != actor_session)
            db.execute(stale)
        if disabled:
            db.execute(
                private_connections.update()
                .where(
                    private_connections.c.owner_id == user_id,
                    private_connections.c.enabled.is_(True),
                )
                .values(enabled=False, status="paused")
            )
        db.execute(
            audit.insert().values(
                actor_id=actor_id,
                action="user_updated",
                target_id=str(user_id),
                created_at=now(),
            )
        )
        return _account(db, user_id)


def delete_account(actor_id, user_id) -> None:
    with engine().begin() as db:
        row = (
            db.execute(sa.select(users).where(users.c.id == user_id).with_for_update())
            .mappings()
            .first()
        )
        if not row:
            raise HTTPException(404, "user_not_found")
        if user_id == actor_id:
            raise HTTPException(409, "cannot_remove_self")
        if _enabled_admins(db, user_id) < 1:
            raise HTTPException(409, "last_admin")
        db.execute(sessions.delete().where(sessions.c.user_id == user_id))
        db.execute(states.delete().where(states.c.user_id == user_id))
        preview_ids = sa.select(previews.c.id).where(previews.c.owner_id == user_id)
        db.execute(jobs.update().where(jobs.c.preview_id.in_(preview_ids)).values(preview_id=None))
        db.execute(previews.delete().where(previews.c.owner_id == user_id))
        schedule_ids = sa.select(briefing_schedules.c.id).where(
            briefing_schedules.c.owner_id == user_id
        )
        db.execute(
            jobs.update().where(jobs.c.schedule_id.in_(schedule_ids)).values(schedule_id=None)
        )
        db.execute(briefing_schedules.delete().where(briefing_schedules.c.owner_id == user_id))
        db.execute(briefings.delete().where(briefings.c.owner_id == user_id))
        db.execute(relationships.delete().where(relationships.c.owner_id == user_id))
        db.execute(private_items.delete().where(private_items.c.owner_id == user_id))
        db.execute(private_connections.delete().where(private_connections.c.owner_id == user_id))
        db.execute(jobs.update().where(jobs.c.owner_id == user_id).values(owner_id=None))
        db.execute(users.delete().where(users.c.id == user_id))
        db.execute(
            audit.insert().values(
                actor_id=actor_id,
                action="user_removed",
                target_id=str(user_id),
                created_at=now(),
            )
        )
