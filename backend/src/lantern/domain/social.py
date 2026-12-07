import re
from urllib.parse import urlsplit

from lantern.domain.content import PolicyError, public_url
from lantern.domain.cve import NVD_CVE_API
from lantern.domain.youtube import (
    channel_id_from_url,
    feed_url,
    is_youtube_feed_url,
    normalize_youtube_source,
)

TELEGRAM_OPTIONS = (
    "showLinkPreview=0&includeTelegraph=0&showInlineButtons=0&showViaBot=0"
    "&showReplyTo=0&showFwdFrom=0&showFwdFromAuthor=0&includeServiceMsg=0"
)
X_OPTIONS = "include_replies=0&include_rts=0&count=20"


def normalize_source(kind: str, value: str) -> str:
    if kind == "nvd":
        url = public_url(value.strip())
        if url.rstrip("/") != NVD_CVE_API.rstrip("/"):
            raise PolicyError("invalid_nvd_endpoint")
        return url
    if kind == "youtube":
        return normalize_youtube_source(value)
    if kind == "rss":
        url = public_url(value)
        channel_id = channel_id_from_url(url)
        if channel_id:
            return feed_url(channel_id)
        if is_youtube_feed_url(url):
            return url
        return url
    if kind not in {"telegram", "x"}:
        raise PolicyError("unsupported_source_type")
    value = value.strip()
    if "://" in value:
        parsed = urlsplit(public_url(value))
        hosts = (
            {"t.me", "telegram.me"}
            if kind == "telegram"
            else {"x.com", "twitter.com", "www.x.com", "www.twitter.com"}
        )
        if parsed.hostname not in hosts or parsed.query or parsed.fragment:
            raise PolicyError("source_profile_required")
        path = parsed.path.strip("/")
        if kind == "telegram" and path.startswith("s/"):
            path = path[2:]
        handle = path
    else:
        handle = value.removeprefix("@")
    pattern = r"[A-Za-z][A-Za-z0-9_]{4,31}" if kind == "telegram" else r"[A-Za-z0-9_]{1,15}"
    if not re.fullmatch(pattern, handle):
        raise PolicyError("invalid_social_handle")
    return ("https://t.me/" if kind == "telegram" else "https://x.com/") + handle.lower()


def rsshub_route(kind: str, source_url: str) -> str:
    canonical = normalize_source(kind, source_url)
    handle = urlsplit(canonical).path.strip("/")
    if kind == "telegram":
        return "/telegram/channel/" + handle + "/" + TELEGRAM_OPTIONS
    if kind == "x":
        return "/twitter/user/" + handle + "/" + X_OPTIONS
    raise PolicyError("unsupported_source_type")
