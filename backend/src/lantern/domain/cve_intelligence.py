"""Distinguish intelligence articles from CVE registry / aggregator feed rows."""

from __future__ import annotations

import re

from lantern.domain.content import PolicyError
from lantern.domain.social import normalize_source

# Feeds that publish CVE catalog rows, not news-style reports.
REGISTRY_FEED_SPECS: tuple[tuple[str, str], ...] = (
    ("rss", "https://vulners.com/rss.xml"),
    ("rss", "https://access.redhat.com/security/data/cve.rss"),
)

_CVE_ID_ONLY_TITLE = re.compile(r"^CVE-\d{4}-\d{4,}\s*$", re.I)
_CVE_REGISTRY_TITLE = re.compile(
    r"^CVE-\d{4}-\d{4,}\s+(A|An) (flaw|issue|vulnerability) has been found\b",
    re.I,
)


def registry_feed_url_set() -> frozenset[str]:
    urls: set[str] = set()
    for adapter_type, raw in REGISTRY_FEED_SPECS:
        try:
            urls.add(normalize_source(adapter_type, raw))
        except PolicyError:
            continue
    return frozenset(urls)


def is_registry_feed_url(url: str) -> bool:
    return url in registry_feed_url_set()


def is_registry_style_title(title: str) -> bool:
    t = title.strip()
    if _CVE_ID_ONLY_TITLE.match(t):
        return True
    if _CVE_REGISTRY_TITLE.match(t):
        return True
    match = re.match(r"^(CVE-\d{4}-\d{4,})\s+(.+)$", t, re.I)
    if not match:
        return False
    tail = match.group(2)
    if re.search(
        r"\b(attackers?|researchers?|warns?|reported|blog|briefing|interview|announces?)\b",
        tail,
        re.I,
    ):
        return False
    if re.search(
        r"\.(java|jsp|php|asp)\b|path traversal|buffer overflow|up to \d",
        tail,
        re.I,
    ):
        return True
    return False


# PostgreSQL ~* patterns for SQLAlchemy (keep aligned with is_registry_style_title).
SQL_TITLE_REGISTRY_PATTERNS: tuple[str, ...] = (
    r"^CVE-\d{4}-\d{4,}\s*$",
    r"^CVE-\d{4}-\d{4,}\s+(A|An) (flaw|issue|vulnerability) has been found",
    r"^CVE-\d{4}-\d{4,}\s+\S+.*\.(java|jsp|php|asp)\b",
    r"^CVE-\d{4}-\d{4,}\s+\S+.*path traversal",
    r"^CVE-\d{4}-\d{4,}\s+\S+.*buffer overflow",
)
