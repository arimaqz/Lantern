"""Resolve local RSSHub gateway settings without requiring shell-exported env vars."""

import os
from pathlib import Path


def _social_dir() -> Path | None:
    """Return the gateway directory. An explicit social dir never falls through to another key."""
    configured = os.getenv("LANTERN_SOCIAL_DIR", "").strip()
    if configured:
        path = Path(configured)
        if path.is_dir() and (path / "gateway_key").is_file():
            return path
        return None
    key_file = os.getenv("LANTERN_RSSHUB_KEY_FILE", "").strip()
    if key_file:
        path = Path(key_file).parent
        if path.is_dir() and (path / "gateway_key").is_file():
            return path
    db_file = os.getenv("LANTERN_DATABASE_URL_FILE", "").strip()
    if db_file:
        path = Path(db_file).resolve().parent / "social"
        if path.is_dir() and (path / "gateway_key").is_file():
            return path
    local = Path.cwd() / ".local" / "social"
    if (local / "gateway_key").is_file():
        return local
    return None


def resolve_rsshub_key_file() -> str:
    explicit = os.getenv("LANTERN_RSSHUB_KEY_FILE", "").strip()
    if explicit:
        return explicit
    social = _social_dir()
    if social:
        return str(social / "gateway_key")
    return ""


def resolve_rsshub_url() -> str:
    explicit = os.getenv("LANTERN_RSSHUB_URL", "").strip()
    if explicit:
        return explicit.rstrip("/")
    social = _social_dir()
    if social:
        url_file = social / "rsshub_url"
        if url_file.is_file():
            return url_file.read_text(encoding="utf-8").strip().rstrip("/")
    return "http://127.0.0.1:1200"
