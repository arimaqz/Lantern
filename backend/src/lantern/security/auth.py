import hashlib
import hmac
import secrets
import threading
from datetime import timedelta

import sqlalchemy as sa
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from fastapi import HTTPException, Request
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.engine import RowMapping

from lantern.config import settings
from lantern.db import engine
from lantern.db.schema import audit, login_attempts, now, sessions, users

hasher = PasswordHasher(time_cost=3, memory_cost=65536, parallelism=2)
DUMMY_HASH = hasher.hash(secrets.token_urlsafe(32))
SESSION_COOKIE = "lantern_session"
CSRF_COOKIE = "lantern_csrf"
AUTH_PASSWORD = "password"
AUTH_LOCAL_ONLY = "local_only"


def session_cookie_value(request: Request) -> str:
    return request.cookies.get(SESSION_COOKIE, "")


LOGIN_WINDOW = timedelta(minutes=15)
LOGIN_LIMIT = 10
# Size against configured Argon2 memory_cost × parallelism vs API container limits.
_verify_slots = threading.BoundedSemaphore(4)


def digest(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def origin_check(request: Request) -> None:
    if request.headers.get("origin") != settings().origin:
        raise HTTPException(403, "origin_denied")


def _rate_keys(username: str, client: str) -> list[str]:
    return [digest("account:" + username.lower()), digest("client:" + client)]


def _attempt_count(attempt: RowMapping, current) -> int:
    if current - attempt["window_start"] < LOGIN_WINDOW:
        return attempt["count"]
    return 0


def login(username: str, password: str, client: str) -> tuple[str, str]:
    if settings().local_only:
        raise HTTPException(403, "local_only")
    current = now()
    keys = _rate_keys(username, client)
    with engine().begin() as db:
        for key in sorted(keys):
            db.execute(
                insert(login_attempts)
                .values(key=key, count=0, window_start=current)
                .on_conflict_do_nothing()
            )
            attempt = (
                db.execute(
                    sa.select(login_attempts).where(login_attempts.c.key == key).with_for_update()
                )
                .mappings()
                .one()
            )
            count = _attempt_count(attempt, current)
            if count >= LOGIN_LIMIT:
                raise HTTPException(429, "login_rate_limited")
            db.execute(
                login_attempts.update()
                .where(login_attempts.c.key == key)
                .values(
                    count=count + 1,
                    window_start=attempt["window_start"] if count else current,
                )
            )
        user = (
            db.execute(sa.select(users).where(users.c.username == username.lower()))
            .mappings()
            .first()
        )
    if not _verify_slots.acquire(blocking=False):
        raise HTTPException(503, "login_busy")
    try:
        try:
            verified: bool = hasher.verify(user["password_hash"] if user else DUMMY_HASH, password)
        except (VerificationError, InvalidHashError):
            verified = False
    finally:
        _verify_slots.release()
    if not user or user["disabled"] or not verified:
        raise HTTPException(401, "invalid_credentials")
    with engine().begin() as db:
        for key in sorted(keys):
            db.execute(
                login_attempts.update()
                .where(login_attempts.c.key == key)
                .values(count=0, window_start=current)
            )
        current_user = (
            db.execute(sa.select(users).where(users.c.id == user["id"]).with_for_update())
            .mappings()
            .first()
        )
        if (
            not current_user
            or current_user["disabled"]
            or current_user["password_hash"] != user["password_hash"]
            or current_user["username"] != user["username"]
        ):
            raise HTTPException(401, "invalid_credentials")
        return persist_session(
            db, current_user["id"], current_user["username"], "login", AUTH_PASSWORD
        )


def persist_session(db, user_id, username: str, action: str, auth_method: str) -> tuple[str, str]:
    if auth_method not in {AUTH_PASSWORD, AUTH_LOCAL_ONLY}:
        raise ValueError("invalid_auth_method")
    token, csrf = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
    current = now()
    from lantern.services.accounts import ensure_profile

    db.execute(sa.delete(sessions).where(sessions.c.user_id == user_id))
    ensure_profile(db, user_id, username)
    db.execute(
        sessions.insert().values(
            user_id=user_id,
            token_hash=digest(token),
            csrf_hash=digest(csrf),
            auth_method=auth_method,
            expires_at=current + timedelta(days=7),
            last_seen_at=current,
        )
    )
    db.execute(audit.insert().values(actor_id=user_id, action=action, created_at=current))
    return token, csrf


def current_user(request: Request) -> dict:
    token = session_cookie_value(request)
    with engine().begin() as db:
        row = (
            db.execute(
                sa.select(
                    users.c.id,
                    users.c.username,
                    users.c.role,
                    users.c.disabled,
                    sessions.c.id.label("session_id"),
                    sessions.c.csrf_hash,
                    sessions.c.expires_at,
                    sessions.c.last_seen_at,
                    sessions.c.auth_method,
                )
                .join(sessions)
                .where(
                    sessions.c.token_hash == digest(token),
                    sessions.c.expires_at > now(),
                    users.c.disabled.is_(False),
                )
            )
            .mappings()
            .first()
        )
        if not row or now() - row["last_seen_at"] > timedelta(hours=12):
            raise HTTPException(401, "authentication_required")
        if settings().local_only:
            if row["auth_method"] not in {AUTH_PASSWORD, AUTH_LOCAL_ONLY}:
                raise HTTPException(401, "authentication_required")
        elif row["auth_method"] != AUTH_PASSWORD:
            raise HTTPException(401, "authentication_required")
        if settings().local_only:
            from lantern.services.accounts import is_local_owner

            if not is_local_owner(db, row["id"], row["username"]):
                raise HTTPException(401, "authentication_required")
        if request.method not in {"GET", "HEAD", "OPTIONS"}:
            origin_check(request)
            if not hmac.compare_digest(
                digest(request.headers.get("x-csrf-token", "")), row["csrf_hash"]
            ):
                raise HTTPException(403, "csrf_denied")
        db.execute(
            sessions.update().where(sessions.c.id == row["session_id"]).values(last_seen_at=now())
        )
    return dict(row)


def admin(request: Request) -> dict:
    user = current_user(request)
    if user["role"] != "admin":
        raise HTTPException(403, "admin_required")
    return user
