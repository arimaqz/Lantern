"""YouTube channel feed URLs and video identity (no API key)."""

from __future__ import annotations

import re
from urllib.parse import parse_qs, urlsplit

from lantern.domain.content import PolicyError, public_url

YOUTUBE_HOSTS = frozenset({"youtube.com", "www.youtube.com", "m.youtube.com", "music.youtube.com"})
FEED_PREFIX = "https://www.youtube.com/feeds/videos.xml?channel_id="
CHANNEL_ID = re.compile(r"^UC[\w-]{22}$")
VIDEO_ID = re.compile(r"^[\w-]{11}$")


def _host(url: str) -> str:
    return (urlsplit(url).hostname or "").lower().removeprefix("www.")


def feed_url(channel_id: str) -> str:
    if not CHANNEL_ID.fullmatch(channel_id):
        raise PolicyError("invalid_youtube_channel")
    return FEED_PREFIX + channel_id


def is_youtube_feed_url(url: str) -> bool:
    try:
        value = urlsplit(public_url(url))
    except PolicyError:
        return False
    if _host(url) not in YOUTUBE_HOSTS:
        return False
    if value.path.rstrip("/") != "/feeds/videos.xml":
        return False
    channel_id = (parse_qs(value.query).get("channel_id") or [""])[0]
    return bool(CHANNEL_ID.fullmatch(channel_id))


def channel_id_from_url(url: str) -> str | None:
    try:
        value = urlsplit(public_url(url))
    except PolicyError:
        return None
    if _host(url) not in YOUTUBE_HOSTS:
        return None
    if value.path.rstrip("/") == "/feeds/videos.xml":
        channel_id = (parse_qs(value.query).get("channel_id") or [""])[0]
        return channel_id if CHANNEL_ID.fullmatch(channel_id) else None
    match = re.fullmatch(r"/channel/([^/]+)", value.path.rstrip("/") or value.path)
    if match and CHANNEL_ID.fullmatch(match.group(1)):
        return match.group(1)
    return None


def normalize_youtube_source(value: str) -> str:
    raw = value.strip()
    if raw.startswith("@"):
        raise PolicyError("youtube_handle_unsupported")
    url = public_url(raw)
    host = _host(url)
    if host not in YOUTUBE_HOSTS:
        raise PolicyError("invalid_youtube_host")
    parsed = urlsplit(url)
    if parsed.username or parsed.password or parsed.fragment:
        raise PolicyError("invalid_youtube_url")
    path = parsed.path.rstrip("/") or parsed.path
    if path.startswith("/@"):
        raise PolicyError("youtube_handle_unsupported")
    if path in {"/watch", "/shorts", "/playlist", "/results"} or path.startswith(
        ("/watch/", "/shorts/", "/playlist/", "/results/")
    ):
        raise PolicyError("youtube_url_unsupported")
    channel_id = channel_id_from_url(url)
    if not channel_id:
        raise PolicyError("invalid_youtube_channel")
    return feed_url(channel_id)


def video_id_from_url(url: str) -> str | None:
    try:
        value = urlsplit(public_url(url))
    except PolicyError:
        return None
    if _host(url) not in YOUTUBE_HOSTS:
        return None
    if value.path.rstrip("/") in {"/watch", "/watch/"}:
        vid = (parse_qs(value.query).get("v") or [""])[0]
        return vid if VIDEO_ID.fullmatch(vid) else None
    match = re.fullmatch(r"/shorts/([^/]+)", value.path.rstrip("/") or value.path)
    if match and VIDEO_ID.fullmatch(match.group(1)):
        return match.group(1)
    match = re.fullmatch(r"/embed/([^/]+)", value.path.rstrip("/") or value.path)
    if match and VIDEO_ID.fullmatch(match.group(1)):
        return match.group(1)
    return None


def watch_url(video_id: str) -> str:
    if not VIDEO_ID.fullmatch(video_id):
        raise PolicyError("invalid_youtube_video")
    return "https://www.youtube.com/watch?v=" + video_id


def canonical_watch_url(url: str) -> str:
    video_id = video_id_from_url(url)
    if video_id:
        return watch_url(video_id)
    return url


def source_identity(url: str, adapter_type: str) -> tuple[str, str]:
    """Stable identity for duplicate subscription checks."""
    channel_id = channel_id_from_url(url)
    if channel_id:
        return ("youtube_channel", channel_id)
    if adapter_type == "youtube":
        raise PolicyError("invalid_youtube_channel")
    return ("url", public_url(url))


def source_identity_key(url: str, adapter_type: str) -> str:
    kind, value = source_identity(url, adapter_type)
    return f"{kind}:{value}"
