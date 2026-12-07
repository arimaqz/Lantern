import os
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from urllib.parse import urlsplit

from lantern.runtime_social import resolve_rsshub_url


def _database_url_from_env() -> str:
    if os.getenv("LANTERN_DATABASE_URL_FILE"):
        return Path(os.environ["LANTERN_DATABASE_URL_FILE"]).read_text().strip()
    return os.environ["DATABASE_URL"]


def maintenance_is_elevated(database_url: str, maintenance_database_url: str) -> bool:
    return maintenance_database_url.strip() != database_url.strip()


def _maintenance_url_from_env(database_url: str) -> str:
    path = os.getenv("LANTERN_MAINTENANCE_DATABASE_URL_FILE")
    if path:
        return Path(path).read_text().strip()
    return database_url


@dataclass(frozen=True)
class Settings:
    database_url: str
    maintenance_database_url: str
    maintenance_elevated: bool
    origin: str
    secure_cookie: bool
    ai_provider: str
    ai_url: str
    ai_model: str
    rsshub_url: str
    local_only: bool


@lru_cache
def settings() -> Settings:
    origin = os.getenv("LANTERN_ORIGIN", "http://127.0.0.1:8080").rstrip("/")
    parsed = urlsplit(origin)
    loopback = parsed.hostname in {"127.0.0.1", "localhost", "testserver"}
    if parsed.scheme != "https" and not loopback:
        raise ValueError("Non-loopback deployments require HTTPS")
    local_only = os.getenv("LANTERN_LOCAL_ONLY", "").strip() == "1"
    if local_only and not loopback:
        raise ValueError("Local-only mode is only available on a loopback address")
    database_url = _database_url_from_env()
    maintenance_database_url = _maintenance_url_from_env(database_url)
    return Settings(
        database_url=database_url,
        maintenance_database_url=maintenance_database_url,
        maintenance_elevated=maintenance_is_elevated(database_url, maintenance_database_url),
        origin=origin,
        secure_cookie=parsed.scheme == "https",
        ai_provider=os.getenv("LANTERN_AI_PROVIDER", "disabled"),
        ai_url=os.getenv("LANTERN_AI_URL", "http://127.0.0.1:11434"),
        ai_model=os.getenv("LANTERN_AI_MODEL", ""),
        rsshub_url=resolve_rsshub_url(),
        local_only=local_only,
    )
