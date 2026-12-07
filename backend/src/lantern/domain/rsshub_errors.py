"""Map RSSHub upstream failures to stable operator-facing error codes."""

from __future__ import annotations

import html
import re

_CODE = re.compile(r"^[a-z][a-z0-9_]{2,63}$")
_ERROR_BLOCK = re.compile(
    r"Error Message:<br/?><code[^>]*>([\s\S]*?)</code>",
    re.IGNORECASE,
)


def extract_rsshub_error_detail(body: bytes, limit: int = 8192) -> str:
    text = body[:limit].decode("utf-8", "replace")
    match = _ERROR_BLOCK.search(text)
    if not match:
        return ""
    raw = html.unescape(re.sub(r"<[^>]+>", " ", match.group(1)))
    return " ".join(raw.split())[:500]


def classify_rsshub_failure(kind: str, http_status: int, detail: str) -> str:
    lower = detail.lower()
    if http_status == 429 or "too many request" in lower:
        return "upstream_429"
    if kind == "telegram":
        if "unable to fetch message feed" in lower or "chat not found" in lower:
            return "telegram_channel_inaccessible"
        if "username is not accepted" in lower or "username invalid" in lower:
            return "telegram_channel_not_found"
    if kind == "x":
        if (
            "incomplete user" in lower
            or "user not found" in lower
            or "does not exist" in lower
            or "could not find user" in lower
        ):
            return "social_profile_not_found"
        if "suspended" in lower:
            return "social_profile_suspended"
        if "blocked" in lower or "not authorized to view" in lower:
            return "social_profile_blocked"
    if http_status >= 500:
        return "rsshub_upstream_unavailable"
    return "rsshub_upstream_unavailable"


def parse_gateway_error_code(raw: bytes) -> str | None:
    import json

    try:
        code = json.loads(raw.decode("utf-8", "replace")[:4096]).get("code")
    except (ValueError, TypeError, json.JSONDecodeError, UnicodeDecodeError):
        return None
    return code if isinstance(code, str) and _CODE.fullmatch(code) else None
