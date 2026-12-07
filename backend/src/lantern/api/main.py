import asyncio
import logging
import os
import uuid
from datetime import date, datetime
from pathlib import Path
from typing import Annotated, Literal
from urllib.parse import urlsplit

import sqlalchemy as sa
from fastapi import Depends, FastAPI, HTTPException, Query, Request, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, PlainTextResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field, SecretStr, model_validator
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.trustedhost import TrustedHostMiddleware

from lantern.ai.registry import models
from lantern.api.responses import (
    CveDetail,
    CvePage,
    CveSyncStatus,
    Dashboard,
    FeedPage,
    ItemDetail,
    SourceResult,
    SourceSuggestion,
    Watchlist,
    WatchlistInboxPage,
    WatchlistRule,
)
from lantern.config import settings
from lantern.db import engine
from lantern.db.schema import jobs, now, sessions, sources
from lantern.domain.content import PolicyError, public_url
from lantern.domain.social import normalize_source
from lantern.security.auth import (
    CSRF_COOKIE,
    SESSION_COOKIE,
    admin,
    current_user,
    login,
    origin_check,
    session_cookie_value,
)
from lantern.security.errors import policy_code
from lantern.services import (
    accounts,
    ai_config,
    ai_queue,
    cve,
    daily,
    exports,
    imports,
    private_telegram,
    reader,
    scheduling,
    social_stack,
    stories,
    stream,
    user_prompts,
    watchlists,
    x_credentials,
)
from lantern.services.backups import WEB_MAX_BYTES as BACKUP_MAX_BYTES
from lantern.services.cve_catalog import ensure_nvd_catalog_source
from lantern.services.cve_intelligence import apply_registry_feed_policy
from lantern.services.cve_news_sources import (
    apply_cve_news_url_migrations,
    archive_retired_cve_news_urls,
    dedupe_cve_catalog_rows,
    ensure_cve_news_sources,
)
from lantern.services.default_sources import archive_retired_catalog_urls, ensure_default_sources

app = FastAPI(title="Lantern", version="0.1.0", docs_url=None, redoc_url=None, openapi_url=None)


def _catalog_startup_step(step: str, action) -> None:
    try:
        with engine().begin() as db:
            action(db)
    except Exception:
        logging.exception("catalog_startup_failed", extra={"step": step})


@app.on_event("startup")
def install_default_sources() -> None:
    if os.environ.get("LANTERN_TEST_MODE"):
        return
    from lantern.jobs.cve_sync import queue_cve_sync
    from lantern.jobs.kev_sync import queue_kev_sync

    # Each step commits separately; one failure must not block the API or other catalog rows.
    _catalog_startup_step(
        "default_sources",
        lambda db: (
            archive_retired_catalog_urls(db),
            ensure_default_sources(db),
        ),
    )
    _catalog_startup_step(
        "cve_news_sources",
        lambda db: (
            archive_retired_cve_news_urls(db),
            apply_cve_news_url_migrations(db),
            ensure_cve_news_sources(db),
            apply_registry_feed_policy(db),
        ),
    )
    _catalog_startup_step(
        "nvd_catalog",
        lambda db: (
            ensure_nvd_catalog_source(db),
            dedupe_cve_catalog_rows(db),
        ),
    )
    try:
        queue_cve_sync()
    except Exception:
        logging.exception("catalog_startup_failed", extra={"step": "queue_cve_sync"})
    try:
        queue_kev_sync()
    except Exception:
        logging.exception("catalog_startup_failed", extra={"step": "queue_kev_sync"})


app.add_middleware(
    TrustedHostMiddleware, allowed_hosts=[urlsplit(settings().origin).hostname or "127.0.0.1"]
)
User = Annotated[dict, Depends(current_user)]
Admin = Annotated[dict, Depends(admin)]


JSON_BODY_LIMIT = 65536
IMPORT_BODY_LIMIT = BACKUP_MAX_BYTES + 1024 * 1024
IMPORT_PREFIX = "/api/v1/imports/"
_import_slots = asyncio.Semaphore(1)


def _body_limit(path: str) -> int | None:
    if path.startswith(IMPORT_PREFIX):
        return None
    return JSON_BODY_LIMIT


@app.middleware("http")
async def headers(request: Request, call_next):
    request.state.request_id = uuid.uuid4().hex
    limit = _body_limit(request.url.path)
    if request.method in {"POST", "PUT", "PATCH"} and limit is not None:
        bounded_body = bytearray()
        async for chunk in request.stream():
            bounded_body.extend(chunk)
            if len(bounded_body) > limit:
                return JSONResponse(
                    {
                        "code": "request_too_large",
                        "message": "Request exceeds limit",
                        "request_id": request.state.request_id,
                    },
                    status_code=413,
                )
        request._body = bytes(bounded_body)
    response = await call_next(request)
    headers = {
        "X-Content-Type-Options": "nosniff",
        "Referrer-Policy": "no-referrer",
        "X-Frame-Options": "DENY",
        "Cache-Control": "no-store",
        "X-Request-ID": request.state.request_id,
        "Cross-Origin-Opener-Policy": "same-origin",
        "Cross-Origin-Resource-Policy": "same-origin",
        "Permissions-Policy": (
            "accelerometer=(), camera=(), geolocation=(), gyroscope=(), "
            "magnetometer=(), microphone=(), payment=(), usb=()"
        ),
        "Content-Security-Policy": (
            "default-src 'self'; script-src 'self'; style-src 'self'; "
            "img-src 'self' data:; connect-src 'self'; object-src 'none'; "
            "frame-src 'none'; worker-src 'none'; frame-ancestors 'none'; "
            "base-uri 'none'; form-action 'self'"
        ),
    }
    if settings().secure_cookie:
        headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    response.headers.update(headers)
    return response


@app.exception_handler(StarletteHTTPException)
async def http_error(request, exc):
    return JSONResponse(
        {
            "code": str(exc.detail),
            "message": str(exc.detail).replace("_", " "),
            "request_id": request.state.request_id,
        },
        status_code=exc.status_code,
    )


@app.exception_handler(RequestValidationError)
async def validation_error(request, exc):
    # Pydantic error payloads can echo passwords or private source data.
    return JSONResponse(
        {
            "code": "invalid_input",
            "message": "Check the submitted fields",
            "request_id": request.state.request_id,
        },
        status_code=422,
    )


@app.exception_handler(PolicyError)
async def policy_error(request, exc):
    code = policy_code(exc)
    return JSONResponse(
        {
            "code": code,
            "message": code.replace("_", " "),
            "request_id": request.state.request_id,
        },
        status_code=422,
    )


@app.exception_handler(IntegrityError)
async def conflict(request, exc):
    return JSONResponse(
        {
            "code": "conflict",
            "message": "Record already exists or changed",
            "request_id": request.state.request_id,
        },
        status_code=409,
    )


@app.exception_handler(SQLAlchemyError)
async def db_error(request, exc):
    logging.exception(
        "database_error",
        extra={"request_id": getattr(request.state, "request_id", None)},
    )
    return JSONResponse(
        {
            "code": "database_unavailable",
            "message": "Database temporarily unavailable",
            "request_id": request.state.request_id,
        },
        status_code=503,
    )


@app.exception_handler(Exception)
async def unexpected_error(request, exc):
    if isinstance(exc, StarletteHTTPException):
        return await http_error(request, exc)
    logging.exception(
        "unexpected_error",
        extra={"request_id": getattr(request.state, "request_id", None)},
    )
    return JSONResponse(
        {
            "code": "unexpected_error",
            "message": "The request could not be completed",
            "request_id": request.state.request_id,
        },
        status_code=500,
    )


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Login(Strict):
    username: str = Field(min_length=1, max_length=100)
    password: str = Field(min_length=1, max_length=1024)


class ProfileChange(Strict):
    display_name: str | None = Field(default=None, min_length=1, max_length=80)
    timezone: str | None = Field(default=None, min_length=1, max_length=100)
    window_timezone: str | None = Field(default=None, min_length=1, max_length=100)
    theme: (
        Literal[
            "dark",
            "light",
            "obsidian",
            "parchment",
            "carbon",
            "snow",
            "pine",
            "sage",
            "slate",
            "fog",
            "dusk",
            "mist",
        ]
        | None
    ) = None
    density: Literal["comfortable", "compact"] | None = None
    columns: int | None = Field(default=None, ge=1, le=3)
    group_stories: bool | None = None


class UserCreate(Strict):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=14, max_length=1024)
    role: Literal["admin", "reader"]
    display_name: str | None = Field(default=None, min_length=1, max_length=80)
    timezone: str | None = Field(default=None, min_length=1, max_length=100)
    density: Literal["comfortable", "compact"] | None = None
    columns: int | None = Field(default=None, ge=1, le=3)
    group_stories: bool | None = None


class UserChange(ProfileChange):
    username: str | None = Field(default=None, min_length=1, max_length=64)
    password: str | None = Field(default=None, min_length=14, max_length=1024)
    role: Literal["admin", "reader"] | None = None
    disabled: bool | None = None


class Source(Strict):
    name: str = Field(min_length=1, max_length=100)
    url: str = Field(max_length=2048)
    adapter_type: Literal["rss", "telegram", "x", "youtube"] = "rss"
    interval_seconds: int = Field(default=900, ge=300, le=604800)

    @model_validator(mode="after")
    def validate_source(self):
        self.url = normalize_source(self.adapter_type, self.url)
        return self


class SourceChange(Strict):
    config_version: int = Field(ge=1)
    name: str | None = Field(default=None, min_length=1, max_length=100)
    enabled: bool | None = None
    archived: bool | None = None
    interval_seconds: int | None = Field(default=None, ge=300, le=604800)
    cve_mentions: bool | None = None


class SourceRemove(Strict):
    config_version: int = Field(ge=1)
    confirm: Literal["REMOVE"]


class VerifySelection(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source_ids: list[uuid.UUID] = Field(default_factory=list, max_length=1000)


class State(Strict):
    read: bool | None = None
    saved: bool | None = None
    note: str | None = Field(default=None, max_length=4000)


class Window(BaseModel):
    model_config = ConfigDict(extra="forbid")
    start: datetime
    end: datetime


class Schedule(Strict):
    frequency: str
    timezone: str = Field(max_length=100)
    hour: int = Field(ge=0, le=23)
    minute: int = Field(ge=0, le=59)


class Enabled(Strict):
    enabled: bool


class AISelection(Strict):
    provider: str = Field(max_length=20)
    model: str = Field(default="", max_length=200)


class PromptEdit(Strict):
    body: str = Field(min_length=1, max_length=4000)


class StoryConfig(Strict):
    mode: Literal["llm", "decision"]
    decision_model: Literal["multilingual"] = "multilingual"
    automatic: bool = False


class RelationshipChange(Strict):
    left_id: uuid.UUID = Field(strict=False)
    right_id: uuid.UUID = Field(strict=False)
    relationship: Literal["same_event", "related", "different", "uncertain"]


class Today(BaseModel):
    # JSON sends calendar days as ISO strings; strict mode rejects that coercion.
    model_config = ConfigDict(extra="forbid")
    timezone: str = Field(min_length=1, max_length=100)
    mode: Literal["auto", "titles"] = "auto"
    day: date | None = None


@app.get("/api/v1/ai/story-config")
def story_config(user: User):
    return stories.configuration()


@app.get("/api/v1/ai/decision-status")
def decision_status(user: Admin):
    from lantern.ai.relationships import status

    return status()


@app.post("/api/v1/ai/story-config")
def configure_stories(data: StoryConfig, user: Admin):
    return stories.configure(data.model_dump(), user["id"])


@app.get("/api/v1/relationships")
def relations(user: User, item_id: uuid.UUID | None = None):
    return stories.list_relations(user["id"], item_id)


@app.post("/api/v1/items/{identity}/relationships", status_code=202)
def classify_item(identity: uuid.UUID, user: User):
    return stories.enqueue(user["id"], identity)


@app.post("/api/v1/relationships")
def correct_relationship(data: RelationshipChange, user: User):
    return stories.correct(user["id"], data.left_id, data.right_id, data.relationship)


class StoryTarget(Strict):
    item_id: uuid.UUID = Field(strict=False)


class StoryMerge(Strict):
    item_id: uuid.UUID = Field(strict=False)
    anchor_item_id: uuid.UUID = Field(strict=False)


@app.post("/api/v1/story-corrections/solo", status_code=204)
def story_solo(body: StoryTarget, user: User):
    from lantern.services import story_corrections

    story_corrections.mark_solo(user["id"], body.item_id)
    return Response(status_code=204)


@app.post("/api/v1/story-corrections/merge", status_code=204)
def story_merge(body: StoryMerge, user: User):
    from lantern.services import story_corrections

    story_corrections.merge_with(user["id"], body.item_id, body.anchor_item_id)
    return Response(status_code=204)


@app.delete("/api/v1/story-corrections/{identity}", status_code=204)
def story_undo(identity: uuid.UUID, user: User):
    from lantern.services import story_corrections

    story_corrections.undo(user["id"], identity)
    return Response(status_code=204)


def _optional_utc_datetime(value: str | None, code: str):
    if not value:
        return None
    import re
    from datetime import UTC, datetime

    value = value.strip()
    if value.endswith("Z"):
        value = value[:-1] + "+00:00"
    # Query strings may decode '+' as a space before the offset.
    if "+" not in value and re.search(r"\d \d{2}:\d{2}(:\d{2})?$", value):
        value = re.sub(r" (\d{2}:\d{2}(:\d{2}(\.\d+)?)?)$", r"+\1", value)
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise HTTPException(422, code) from exc
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


@app.get("/api/v1/overview/since-briefing")
def since_briefing_api(
    user: User,
    limit: int = 20,
    cutoff: str | None = Query(default=None, max_length=96),
    as_of: str | None = Query(default=None, max_length=96),
):
    from lantern.services import since_briefing

    return since_briefing.since_briefing(
        user["id"],
        limit=limit,
        cutoff=_optional_utc_datetime(cutoff, "invalid_cutoff"),
        as_of=_optional_utc_datetime(as_of, "invalid_as_of"),
    )


@app.get("/api/v1/collections")
def list_collections_api(user: User):
    from lantern.services import collections

    return collections.list_collections(user["id"])


@app.post("/api/v1/collections", status_code=201)
def create_collection_api(user: User, body: dict):
    from lantern.services import collections

    return collections.create_collection(user["id"], body["name"])


@app.patch("/api/v1/collections/{identity}")
def rename_collection_api(user: User, identity: uuid.UUID, body: dict):
    from lantern.services import collections

    return collections.rename_collection(user["id"], identity, body["name"])


@app.delete("/api/v1/collections/{identity}", status_code=204)
def delete_collection_api(user: User, identity: uuid.UUID):
    from lantern.services import collections

    collections.delete_collection(user["id"], identity)
    return Response(status_code=204)


@app.get("/api/v1/collections/{identity}/items")
def collection_items_api(user: User, identity: uuid.UUID):
    from lantern.services import collections

    return collections.collection_items(user["id"], identity)


@app.post("/api/v1/collections/{identity}/items", status_code=201)
def collection_add_api(user: User, identity: uuid.UUID, body: dict):
    from lantern.services import collections

    return collections.add_member(
        user["id"],
        identity,
        item_id=body.get("item_id"),
        cve_id=body.get("cve_id"),
        note=body.get("note", ""),
    )


@app.patch("/api/v1/collections/{identity}/items/{member_id}")
def collection_note_api(user: User, identity: uuid.UUID, member_id: uuid.UUID, body: dict):
    from lantern.services import collections

    return collections.update_member_note(user["id"], identity, member_id, body.get("note", ""))


@app.delete("/api/v1/collections/{identity}/items/{member_id}", status_code=204)
def collection_remove_api(user: User, identity: uuid.UUID, member_id: uuid.UUID):
    from lantern.services import collections

    collections.remove_member(user["id"], identity, member_id)


@app.get("/api/v1/collections/{identity}/export")
def collection_export(user: User, identity: uuid.UUID):
    from lantern.services import collections

    body = collections.export_markdown(user["id"], identity)
    return PlainTextResponse(
        body,
        media_type="text/markdown",
        headers={"Content-Disposition": 'attachment; filename="collection.md"'},
    )


@app.post("/api/v1/daily-summaries", status_code=202)
def today_summary(data: Today, user: User):
    return daily.enqueue(user["id"], data.timezone, data.mode, data.day)


@app.get("/api/v1/ai/providers")
def ai_providers(user: User):
    return [
        {"id": "ollama", "label": "Ollama"},
        {"id": "lmstudio", "label": "LM Studio"},
        {"id": "unsloth", "label": "Unsloth Desktop"},
    ]


@app.get("/api/v1/ai/models")
def ai_models(user: Admin, provider: str = Query(max_length=20)):
    return models(provider)


@app.post("/api/v1/ai/selection")
def select_ai(data: AISelection, user: Admin):
    return ai_config.select(data.provider, data.model, user["id"])


@app.get("/api/v1/ai/prompts")
def ai_prompts(user: User):
    return user_prompts.listing(user["id"])


@app.put("/api/v1/ai/prompts/{key}")
def save_ai_prompt(key: str, data: PromptEdit, user: User):
    return user_prompts.save(user["id"], key, data.body)


@app.post("/api/v1/ai/prompts/{key}/reset")
def reset_ai_prompt(key: str, user: User):
    return user_prompts.reset(user["id"], key)


@app.post("/api/v1/source-previews", status_code=202)
def preview(data: Source, user: Admin):
    return scheduling.preview_source(data.url, user["id"], data.adapter_type)


@app.get("/api/v1/briefing-schedules")
def schedules(user: User):
    return scheduling.list_schedules(user["id"])


@app.post("/api/v1/briefing-schedules", status_code=201)
def add_schedule(data: Schedule, user: User):
    return scheduling.add_schedule(user["id"], data.model_dump())


@app.patch("/api/v1/briefing-schedules/{identity}")
def update_schedule(identity: uuid.UUID, data: Enabled, user: User):
    return scheduling.toggle_schedule(user["id"], identity, data.enabled)


@app.get("/api/v1/health/live")
def live():
    return {"status": "alive"}


@app.get("/api/v1/health/ready")
def ready():
    with engine().connect() as db:
        db.execute(sa.text("SELECT 1"))
    return {"status": "ready"}


def _attach_session(response: JSONResponse, token: str, csrf: str) -> JSONResponse:
    response.set_cookie(
        SESSION_COOKIE,
        token,
        httponly=True,
        secure=settings().secure_cookie,
        samesite="strict",
        max_age=604800,
        path="/",
    )
    response.set_cookie(
        CSRF_COOKIE,
        csrf,
        httponly=False,
        secure=settings().secure_cookie,
        samesite="strict",
        max_age=604800,
        path="/",
    )
    return response


def _accounts_available() -> None:
    if settings().local_only:
        raise HTTPException(404, "not_found")


@app.post("/api/v1/auth/login")
def sign_in(data: Login, request: Request):
    origin_check(request)
    old = session_cookie_value(request)
    token, csrf = login(
        data.username, data.password, request.client.host if request.client else "unknown"
    )
    if old:
        from lantern.security.auth import digest

        with engine().begin() as db:
            db.execute(sessions.delete().where(sessions.c.token_hash == digest(old)))
    return _attach_session(JSONResponse({"csrf_token": csrf}), token, csrf)


@app.post("/api/v1/auth/local")
def local_sign_in(request: Request):
    origin_check(request)
    token, csrf, account = accounts.open_local_session()
    return _attach_session(JSONResponse({"csrf_token": csrf, "user": account}), token, csrf)


@app.post("/api/v1/auth/logout")
def sign_out(user: User):
    with engine().begin() as db:
        db.execute(sessions.delete().where(sessions.c.id == user["session_id"]))
    response = JSONResponse({"status": "signed_out"})
    for name in (SESSION_COOKIE, CSRF_COOKIE):
        response.delete_cookie(name, path="/")
    return response


@app.get("/api/v1/auth/me")
def me(user: User):
    account = accounts.own_account(user["id"])
    account["local_only"] = settings().local_only
    return account


@app.patch("/api/v1/auth/profile")
def update_profile(data: ProfileChange, user: User):
    account = accounts.update_own_profile(user["id"], data.model_dump(exclude_unset=True))
    account["local_only"] = settings().local_only
    return account


@app.get("/api/v1/users")
def list_users(user: Admin):
    _accounts_available()
    return accounts.list_accounts()


@app.post("/api/v1/users", status_code=201)
def create_user(data: UserCreate, user: Admin):
    _accounts_available()
    return accounts.create_account(user["id"], data.model_dump(exclude_unset=True))


@app.patch("/api/v1/users/{identity}")
def update_user(identity: uuid.UUID, data: UserChange, user: Admin):
    _accounts_available()
    return accounts.update_account(
        user["id"], user["session_id"], identity, data.model_dump(exclude_unset=True)
    )


@app.delete("/api/v1/users/{identity}", status_code=204)
def delete_user(identity: uuid.UUID, user: Admin):
    _accounts_available()
    accounts.delete_account(user["id"], identity)
    return Response(status_code=204)


@app.get("/api/v1/openapi.json")
def contract(user: User):
    return app.openapi()


@app.get("/api/v1/dashboard", response_model=Dashboard)
def dashboard(user: User, timezone: str = Query(default="UTC", max_length=100)):
    return stream.dashboard(user["id"], timezone, "today")


@app.get("/api/v1/sources", response_model=list[SourceResult])
def source_list(user: User):
    return reader.source_list()


@app.get("/api/v1/sources/suggestions", response_model=list[SourceSuggestion])
def source_suggestions(user: Admin):
    from lantern.services.source_catalog import list_source_suggestions

    return list_source_suggestions(user["id"])


@app.post("/api/v1/sources", status_code=201, response_model=SourceResult)
def add_source(data: Source, user: Admin):
    return reader.add_source(data.model_dump(), user["id"])


@app.patch("/api/v1/sources/{identity}", response_model=SourceResult)
def update_source(identity: uuid.UUID, data: SourceChange, user: Admin):
    return reader.change_source(identity, data.model_dump(exclude_none=True), user["id"])


@app.post("/api/v1/sources/{identity}/remove", response_model=SourceResult)
def remove_source(identity: uuid.UUID, data: SourceRemove, user: Admin):
    return reader.remove_source(identity, data.config_version, user["id"])


@app.post("/api/v1/sources/verify", status_code=202)
def verify_sources(data: VerifySelection, user: Admin):
    ids = data.source_ids or None
    return reader.queue_verify(user["id"], ids)


@app.post("/api/v1/sources/{identity}/verify", status_code=202)
def verify_source(identity: uuid.UUID, user: Admin):
    return reader.enqueue("verify", user["id"], source_id=identity)


@app.post("/api/v1/sources/{identity}/refresh", status_code=202)
def refresh(identity: uuid.UUID, user: Admin):
    with engine().connect() as db:
        row = (
            db.execute(sa.select(sources.c.adapter_type).where(sources.c.id == identity))
            .mappings()
            .first()
        )
    if row and row["adapter_type"] == "nvd":
        return reader.enqueue("cve_sync", user["id"], source_id=identity)
    return reader.enqueue("ingest", user["id"], source_id=identity)


@app.get("/api/v1/sources/{identity}/runs")
def source_runs(identity: uuid.UUID, user: Admin):
    from lantern.services import source_diagnostics

    return source_diagnostics.source_run_history(identity)


@app.get("/api/v1/catalog/sync", response_model=CveSyncStatus)
def catalog_sync(user: User):
    from lantern.services.cve_catalog_status import catalog_sync_status

    return catalog_sync_status()


@app.post("/api/v1/catalog/kev/refresh", status_code=202)
def refresh_kev_catalog(user: Admin):
    return reader.enqueue("kev_sync", user["id"])


CveSeverity = Literal["critical", "high", "medium", "low", "unknown"]


@app.get("/api/v1/cves", response_model=CvePage)
def list_cves(
    user: User,
    q: str = Query(default="", max_length=300),
    severity: list[CveSeverity] = Query(default=[]),
    period: Literal["today", "24h", "7d", "30d", "all"] = "30d",
    timezone: str = Query(default="UTC", max_length=100),
    in_news: Literal["", "yes", "no"] = "",
    known_exploited: Literal["", "yes", "no"] = "",
    sort: Literal["published", "kev_added"] = "published",
    cursor: str | None = Query(default=None, max_length=200),
    limit: int = Query(default=50, ge=1, le=100),
):
    return cve.list_cves(
        owner_id=user["id"],
        q=q,
        severities=severity,
        period=period,
        timezone=timezone,
        in_news=in_news,
        known_exploited=known_exploited,
        sort=sort,
        cursor=cursor,
        limit=limit,
    )


@app.get("/api/v1/cves/{cve_id}", response_model=CveDetail)
def cve_detail(cve_id: str, user: User):
    return cve.get_cve_detail(cve_id)


@app.get("/api/v1/watchlists", response_model=list[Watchlist])
def list_watchlists_api(user: User):
    return watchlists.list_watchlists(user["id"])


class WatchlistCreate(Strict):
    name: str = Field(min_length=1, max_length=120)


class WatchlistRuleCreate(Strict):
    rule_type: Literal["cve_id", "vendor", "product", "keyword"]
    value: str = Field(min_length=1, max_length=500)


class WatchlistUpdate(Strict):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    enabled: bool | None = None


class InboxRead(Strict):
    read: bool = True


@app.post("/api/v1/watchlists", status_code=201, response_model=Watchlist)
def create_watchlist_api(user: User, body: WatchlistCreate):
    row = watchlists.create_watchlist(user["id"], body.name)
    return {**row, "rule_count": 0}


@app.patch("/api/v1/watchlists/{watchlist_id}", response_model=Watchlist)
def update_watchlist_api(user: User, watchlist_id: uuid.UUID, body: WatchlistUpdate):
    row = watchlists.update_watchlist(
        user["id"],
        watchlist_id,
        name=body.name,
        enabled=body.enabled,
    )
    rules = watchlists.list_rules(user["id"], watchlist_id)
    return {**row, "rule_count": len(rules)}


@app.delete("/api/v1/watchlists/{watchlist_id}", status_code=204)
def delete_watchlist_api(user: User, watchlist_id: uuid.UUID):
    watchlists.delete_watchlist(user["id"], watchlist_id)


@app.get("/api/v1/watchlists/{watchlist_id}/rules", response_model=list[WatchlistRule])
def list_watchlist_rules(user: User, watchlist_id: uuid.UUID):
    return watchlists.list_rules(user["id"], watchlist_id)


@app.post("/api/v1/watchlists/{watchlist_id}/rules", response_model=WatchlistRule)
def add_watchlist_rule(user: User, watchlist_id: uuid.UUID, body: WatchlistRuleCreate):
    return watchlists.add_rule(
        user["id"],
        watchlist_id,
        body.rule_type,
        body.value,
    )


@app.delete("/api/v1/watchlists/{watchlist_id}/rules/{rule_id}", status_code=204)
def delete_watchlist_rule(user: User, watchlist_id: uuid.UUID, rule_id: uuid.UUID):
    watchlists.delete_rule(user["id"], watchlist_id, rule_id)


@app.get("/api/v1/watchlists/{watchlist_id}/preview")
def preview_watchlist(user: User, watchlist_id: uuid.UUID):
    return watchlists.preview(user["id"], watchlist_id)


@app.get("/api/v1/watchlist-inbox", response_model=WatchlistInboxPage)
def watchlist_inbox(
    user: User,
    unread_only: bool = False,
    limit: int = Query(default=50, ge=1, le=100),
):
    return watchlists.inbox_list(user["id"], unread_only=unread_only, limit=limit)


@app.post("/api/v1/watchlist-inbox/{entry_id}/read")
def mark_inbox_read(user: User, entry_id: uuid.UUID, body: InboxRead):
    return watchlists.inbox_mark_read(user["id"], entry_id, body.read)


@app.get("/api/v1/items", response_model=FeedPage)
def list_items(
    user: User,
    q: str = Query(default="", max_length=300),
    source: str | None = Query(default=None, max_length=100),
    saved: bool = False,
    unread: bool = False,
    cursor: str | None = Query(default=None, max_length=200),
    limit: int = Query(default=50, ge=1, le=100),
    source_kind: Literal["", "rss", "telegram", "x", "youtube", "other"] = "",
    period: Literal["today", "24h", "7d", "all"] = "all",
    timezone: str = Query(default="UTC", max_length=100),
    grouped: bool = False,
    story: uuid.UUID | None = None,
    first_seen_after: str | None = Query(default=None, max_length=96),
    first_seen_before: str | None = Query(default=None, max_length=96),
    collection: uuid.UUID | None = None,
):
    return stream.list_items(
        user["id"],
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
        first_seen_after=_optional_utc_datetime(first_seen_after, "invalid_first_seen_after"),
        first_seen_before=_optional_utc_datetime(first_seen_before, "invalid_first_seen_before"),
        collection_id=collection,
    )


@app.get("/api/v1/items/{identity}", response_model=ItemDetail)
def item(identity: uuid.UUID, user: User):
    return stream.item_detail(identity, user["id"])


@app.patch("/api/v1/items/{identity}/state")
def state(identity: uuid.UUID, data: State, user: User):
    values = data.model_dump(exclude_none=True)
    if not values:
        raise HTTPException(422, "state_required")
    return stream.set_state(identity, user["id"], values)


@app.post("/api/v1/items/{identity}/summaries", status_code=202)
def summarize(identity: uuid.UUID, user: User, force: bool = Query(False)):
    if ai_config.selection()["provider"] == "disabled":
        raise HTTPException(409, "ai_disabled")
    return reader.enqueue("summary", user["id"], item_id=identity, force=force)


@app.get("/api/v1/ai/queue")
def ai_queue_status(user: User):
    return ai_queue.for_user(user["id"])


@app.get("/api/v1/ai/status")
def ai_status(user: User):
    selected = ai_config.selection()
    status = (
        models(selected["provider"])["status"] if selected["provider"] != "disabled" else "disabled"
    )
    with engine().connect() as db:
        last = db.scalar(
            sa.select(jobs.c.status)
            .where(jobs.c.owner_id == user["id"], jobs.c.kind.in_(["summary", "daily_summary"]))
            .order_by(jobs.c.run_after.desc())
            .limit(1)
        )
    return {
        "provider": selected["provider"],
        "model": selected["model"],
        "enabled": selected["provider"] != "disabled" and bool(selected["model"]),
        "connection": status,
        "generation_status": last,
        "verification": "Operator model evaluation required; no automatic download",
    }


@app.get("/api/v1/jobs")
def job_list(user: User, active: bool = True, recent: bool = False):
    from lantern.services import job_activity

    return job_activity.list_for_user(
        user["id"],
        active_only=active and not recent,
        include_ingest=user["role"] == "admin",
    )


@app.get("/api/v1/jobs/{identity}")
def job(identity: uuid.UUID, user: User):
    with engine().connect() as db:
        row = db.execute(sa.select(jobs).where(jobs.c.id == identity)).mappings().first()
        if not row or (user["role"] != "admin" and row["owner_id"] != user["id"]):
            raise HTTPException(404, "job_not_found")
        return dict(row)


@app.post("/api/v1/jobs/{identity}/cancel")
def cancel_job(identity: uuid.UUID, user: User):
    return scheduling.cancel_job(identity, user["id"], user["role"] == "admin")


@app.post("/api/v1/jobs/dismiss-recent", status_code=204)
def dismiss_recent_jobs(user: User):
    from lantern.services import job_activity

    job_activity.dismiss_recent(user["id"])
    return Response(status_code=204)


@app.post("/api/v1/jobs/{identity}/dismiss", status_code=204)
def dismiss_job(identity: uuid.UUID, user: User):
    from lantern.services import job_activity

    job_activity.dismiss(user["id"], identity)
    return Response(status_code=204)


@app.get("/api/v1/briefings")
def briefings(user: User):
    return reader.briefing_list(user["id"])


@app.post("/api/v1/briefings", status_code=201)
def briefing(data: Window, user: User):
    return reader.create_briefing(user["id"], data.start, data.end)


@app.delete("/api/v1/briefings/{identity}", status_code=204)
def remove_briefing(identity: uuid.UUID, user: User):
    reader.delete_briefing(identity, user["id"])


@app.get("/api/v1/briefings/{identity}/export")
def export(identity: uuid.UUID, user: User):
    value = reader.get_briefing(identity, user["id"])

    # Escape Markdown source text so feed content cannot inject export links/images.
    def plain(text):
        import re

        return re.sub(r"([\\`*_{}\[\]<>()#!|])", r"\\\1", text)

    from lantern.services.briefing_refs import normalize_briefing_body, ref_display_label

    body = normalize_briefing_body(dict(value["body"]))
    items = body.get("items") or []
    lines = ["# " + plain(value["title"]), "", plain(body["coverage"]), ""]
    if body["kind"] == "daily_summary":
        lines.append("AI generated · " + plain(body.get("model_id") or ""))
        for point in body.get("points") or []:
            refs = point.get("evidence_ids") or point.get("citation_ids") or []
            labels = [ref_display_label(c, items) for c in refs]
            lines.extend(
                [
                    plain(point["text"])
                    + " "
                    + " ".join("[" + plain(label) + "]" for label in labels),
                    "",
                ]
            )
    for member in items:
        heading = plain(member["title"])
        if member.get("kind") == "cve" and member.get("cve_id"):
            heading = plain(member["cve_id"]) + " · " + heading
        lines.extend([f"## [{member['citation']}] {heading}", plain(member["excerpt"]), ""])
    lines.extend(["## Original sources", ""])
    for member in items:
        for url in member["urls"]:
            try:
                safe = public_url(url)
            except PolicyError:
                continue
            lines.append(f"[{member['citation']}] {plain(safe)}")
    return PlainTextResponse(
        "\n".join(lines),
        media_type="text/markdown",
        headers={"Content-Disposition": 'attachment; filename="lantern-digest.md"'},
    )


@app.get("/api/v1/private-telegram")
def private_status(user: User):
    return private_telegram.connection(user["id"])


@app.patch("/api/v1/private-telegram")
def private_toggle(data: Enabled, user: User):
    return private_telegram.toggle(user["id"], data.enabled)


@app.get("/api/v1/private-telegram/items")
def private_list(
    user: User,
    q: str = Query(default="", max_length=300),
    period: Literal["all", "today", "24h", "7d"] = "all",
    timezone: str = Query(default="UTC", max_length=100),
    cursor: str | None = Query(default=None, max_length=200),
    limit: int = Query(default=50, ge=1, le=100),
):
    return private_telegram.list_posts(user["id"], q, period, timezone, cursor, limit)


@app.get("/api/v1/private-telegram/items/{identity}")
def private_detail(identity: uuid.UUID, user: User):
    return private_telegram.detail(user["id"], identity)


@app.patch("/api/v1/private-telegram/items/{identity}/state")
def private_state(identity: uuid.UUID, data: State, user: User):
    values = data.model_dump(exclude_none=True)
    if not values:
        raise HTTPException(422, "state_required")
    return private_telegram.state(user["id"], identity, values)


@app.post("/api/v1/sources/{identity}/reconnect", status_code=202)
def reconnect_x(identity: uuid.UUID, user: Admin):
    source = next((s for s in reader.source_list() if s["id"] == identity), None)
    if not source or source["adapter_type"] != "x":
        raise HTTPException(404, "x_source_not_found")
    if source["health"] == "rate_limited" and source["next_due_at"] > now():
        raise HTTPException(409, "source_in_backoff")
    reader.change_source(
        identity, {"config_version": source["config_version"], "enabled": True}, user["id"]
    )
    return reader.enqueue("ingest", user["id"], source_id=identity)


class ExportApp(Strict):
    passphrase: SecretStr = Field(min_length=14, max_length=256)


class ExportSources(BaseModel):
    # Not model-wide strict: JSON UUID strings must coerce.
    model_config = ConfigDict(extra="forbid")
    groups: list[Literal["rss", "telegram", "x", "youtube", "other"]] = Field(
        default_factory=list, max_length=4
    )
    source_ids: list[uuid.UUID] = Field(default_factory=list, max_length=1000)
    catalog_sync: list[Literal["kev"]] = Field(default_factory=list, max_length=1)

    @model_validator(mode="after")
    def needs_selection(self):
        if not self.groups and not self.source_ids and not self.catalog_sync:
            raise ValueError("selection_required")
        return self


class XCredential(Strict):
    token: SecretStr


@app.get("/api/v1/x-credentials")
def x_credential_status(user: Admin):
    return x_credentials.status()


@app.post("/api/v1/x-credentials", status_code=202)
def x_credential_save(data: XCredential, user: Admin):
    return x_credentials.change(user["id"], data.token.get_secret_value())


@app.post("/api/v1/x-credentials/remove", status_code=202)
def x_credential_remove(user: Admin):
    return x_credentials.change(user["id"])


@app.post("/api/v1/x-credentials/retry", status_code=202)
def x_credential_retry(user: Admin):
    return x_credentials.change(user["id"], retry=True)


@app.get("/api/v1/social-stack")
def social_stack_status(user: Admin):
    return social_stack.status()


@app.post("/api/v1/social-stack/start", status_code=202)
def social_stack_start(user: Admin):
    return social_stack.request(user["id"], "start")


@app.post("/api/v1/social-stack/stop", status_code=202)
def social_stack_stop(user: Admin):
    return social_stack.request(user["id"], "stop")


@app.post("/api/v1/exports/app")
def export_app(data: ExportApp, user: Admin):
    payload, meta = exports.export_app_backup(data.passphrase.get_secret_value(), user["id"])
    stamp = now().strftime("%Y%m%d")
    return Response(
        content=payload,
        media_type="application/octet-stream",
        headers={
            "Content-Disposition": f'attachment; filename="lantern-backup-{stamp}.lantern"',
            "X-Export-Rows": str(meta.get("rows", 0)),
        },
    )


@app.post("/api/v1/exports/sources")
def export_selected_sources(data: ExportSources, user: Admin):
    body, filename, media_type = exports.export_sources(
        user["id"],
        data.groups,
        data.source_ids,
        catalog_sync=list(data.catalog_sync),
    )
    return Response(
        content=body,
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


async def bounded_upload(file: UploadFile) -> bytes:
    chunks: list[bytes] = []
    size = 0
    while True:
        part = await file.read(1024 * 1024)
        if not part:
            break
        size += len(part)
        if size > BACKUP_MAX_BYTES:
            raise HTTPException(413, "import_too_large")
        chunks.append(part)
    if not chunks:
        raise HTTPException(422, "import_file_required")
    return b"".join(chunks)


def limit_import_body(request: Request, limit: int) -> Request:
    receive = request.receive
    size = 0

    async def bounded_receive():
        nonlocal size
        message = await receive()
        size += len(message.get("body", b""))
        if size > limit:
            from starlette.formparsers import MultiPartException

            raise MultiPartException("Import exceeds the upload limit")
        return message

    return Request(request.scope, bounded_receive)


@app.post("/api/v1/imports/app")
async def import_app_backup(request: Request):
    from starlette.concurrency import run_in_threadpool

    user = await run_in_threadpool(admin, request)
    if _import_slots.locked():
        raise HTTPException(409, "restore_in_progress")
    async with _import_slots:
        return await _restore_uploaded_backup(request, user)


async def _restore_uploaded_backup(request: Request, user: dict):
    from starlette.concurrency import run_in_threadpool

    request = limit_import_body(request, IMPORT_BODY_LIMIT)
    async with request.form(max_files=1, max_fields=2) as form:
        confirm = str(form.get("confirm") or "")
        passphrase = str(form.get("passphrase") or "")
        upload = form.get("file")
        if confirm != "REPLACE":
            raise HTTPException(422, "import_confirm_required")
        if not 14 <= len(passphrase) <= 256:
            raise HTTPException(422, "backup_passphrase_invalid")
        if upload is None or not hasattr(upload, "read"):
            raise HTTPException(422, "import_file_required")
        raw = await bounded_upload(upload)  # type: ignore[arg-type]
    if not raw.startswith(b"SIGNALBK1"):
        raise HTTPException(422, "unsupported_backup_format")
    result = await run_in_threadpool(
        imports.import_app_backup, raw, passphrase, user["id"], user["username"]
    )
    return {
        **result,
        "message": "Application data replaced. Sign in with the restored account.",
    }


@app.post("/api/v1/imports/sources/opml/preview")
async def import_opml_preview(request: Request):
    from starlette.concurrency import run_in_threadpool

    from lantern.services import opml_sources

    user = await run_in_threadpool(admin, request)
    request = limit_import_body(request, 2 * 1024 * 1024)
    async with request.form(max_files=1, max_fields=0) as form:
        upload = form.get("file")
        if upload is None or not hasattr(upload, "read"):
            raise HTTPException(422, "import_file_required")
        raw = await bounded_upload(upload)  # type: ignore[arg-type]
    return await run_in_threadpool(opml_sources.preview_opml, user["id"], raw)


@app.post("/api/v1/imports/sources/opml")
async def import_opml_apply(request: Request):
    from starlette.concurrency import run_in_threadpool

    from lantern.services import opml_sources

    user = await run_in_threadpool(admin, request)
    request = limit_import_body(request, 2 * 1024 * 1024)
    async with request.form(max_files=1, max_fields=4) as form:
        upload = form.get("file")
        update_existing = str(form.get("update_existing") or "").lower() == "true"
        if upload is None or not hasattr(upload, "read"):
            raise HTTPException(422, "import_file_required")
        raw = await bounded_upload(upload)  # type: ignore[arg-type]
    return await run_in_threadpool(
        opml_sources.apply_opml, user["id"], raw, update_existing=update_existing
    )


@app.post("/api/v1/exports/sources/opml")
def export_opml(data: ExportSources, user: Admin):
    from lantern.services import opml_sources

    body, filename = opml_sources.export_opml_rss(
        user["id"], [str(g) for g in data.groups], data.source_ids
    )
    return Response(
        content=body,
        media_type="application/xml",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@app.post("/api/v1/imports/sources")
async def import_source_bundle(request: Request):
    from starlette.concurrency import run_in_threadpool

    user = await run_in_threadpool(admin, request)
    request = limit_import_body(request, 4 * 1024 * 1024)
    async with request.form(max_files=1, max_fields=0) as form:
        upload = form.get("file")
        if upload is None or not hasattr(upload, "read"):
            raise HTTPException(422, "import_file_required")
        raw = await bounded_upload(upload)  # type: ignore[arg-type]
    return await run_in_threadpool(imports.import_sources_json, user["id"], raw)


dist = Path(__file__).resolve().parents[4] / "frontend" / "dist"
if dist.exists():
    app.mount("/", StaticFiles(directory=dist, html=True), name="frontend")
