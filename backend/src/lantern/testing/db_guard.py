"""Enforce disposable PostgreSQL targets during automated tests."""

from __future__ import annotations

import os
from pathlib import Path
from urllib.parse import urlsplit

import sqlalchemy as sa

DISPOSABLE_PREFIX = "lantern_test"
ALLOWED_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})


def _database_name(url: str) -> str:
    return urlsplit(url).path.rsplit("/", 1)[-1]


def _database_host(url: str) -> str:
    return (urlsplit(url).hostname or "").lower()


def _file_database_url() -> str | None:
    path = os.getenv("LANTERN_DATABASE_URL_FILE")
    if not path:
        return None
    return Path(path).read_text(encoding="utf-8").strip()


def effective_database_url() -> str:
    from lantern.config import settings
    from lantern.db import engine, maintenance_engine

    settings.cache_clear()
    engine.cache_clear()
    maintenance_engine.cache_clear()
    return settings().database_url


def assert_disposable_test_database() -> str:
    env_url = os.environ.get("DATABASE_URL", "").strip()
    file_url = _file_database_url()
    if file_url and env_url and _database_name(file_url) != _database_name(env_url):
        raise SystemExit(
            "DATABASE_URL and LANTERN_DATABASE_URL_FILE must reference the same "
            "database during tests"
        )
    url = effective_database_url()
    name = _database_name(url)
    if not name.startswith(DISPOSABLE_PREFIX):
        raise SystemExit(
            f"Tests require a disposable database named {DISPOSABLE_PREFIX}*; refused {name!r}"
        )
    host = _database_host(url)
    if host not in ALLOWED_HOSTS:
        raise SystemExit(f"Tests refuse non-local database host {host!r}")
    from lantern.db import engine

    with engine().connect() as db:
        connected = db.scalar(sa.text("SELECT current_database()"))
        if connected != name:
            raise SystemExit(
                f"Engine is connected to {connected!r}, but configuration selected {name!r}"
            )
    return url
