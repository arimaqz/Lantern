"""Frozen source identity rules for Alembic 0024. Do not import application URL code."""

from __future__ import annotations

import re
from urllib.parse import parse_qs, urlsplit, urlunsplit

_CHANNEL_ID = re.compile(r"^UC[\w-]{22}$")
_VIDEO_ID = re.compile(r"^[\w-]{11}$")
_YOUTUBE_HOSTS = frozenset({"youtube.com", "www.youtube.com", "m.youtube.com", "music.youtube.com"})
_FEED_PREFIX = "https://www.youtube.com/feeds/videos.xml?channel_id="


def _host(url: str) -> str:
    return (urlsplit(url).hostname or "").lower().removeprefix("www.")


def _public_url(value: str) -> str:
    """Subset of production public_url sufficient for stored source URLs."""
    if len(value) > 2048 or "\\" in value:
        raise ValueError("unsafe_url")
    parsed = urlsplit(value)
    host = (parsed.hostname or "").lower()
    if parsed.scheme not in {"http", "https"} or not host or parsed.username or parsed.password:
        raise ValueError("unsafe_url")
    if parsed.port not in {None, 80 if parsed.scheme == "http" else 443}:
        raise ValueError("unsafe_port")
    path = parsed.path or "/"
    netloc = f"[{host}]" if ":" in host else host
    return urlunsplit((parsed.scheme, netloc, path, parsed.query, ""))


def migration_channel_id(url: str) -> str | None:
    try:
        value = urlsplit(_public_url(url))
    except ValueError:
        return None
    if _host(url) not in _YOUTUBE_HOSTS:
        return None
    if value.path.rstrip("/") == "/feeds/videos.xml":
        channel_id = (parse_qs(value.query).get("channel_id") or [""])[0]
        return channel_id if _CHANNEL_ID.fullmatch(channel_id) else None
    match = re.fullmatch(r"/channel/([^/]+)", value.path.rstrip("/") or value.path)
    if match and _CHANNEL_ID.fullmatch(match.group(1)):
        return match.group(1)
    return None


def migration_identity_key(url: str, adapter_type: str) -> str:
    channel_id = migration_channel_id(url)
    if channel_id:
        return f"youtube_channel:{channel_id}"
    if adapter_type == "youtube":
        return f"url:{url}"
    try:
        normalized = _public_url(url)
    except ValueError:
        normalized = url
    return f"url:{normalized}"
