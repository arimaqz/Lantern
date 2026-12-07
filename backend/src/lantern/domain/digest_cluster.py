"""Conservative title-only digest clustering without inference or DB access."""

from __future__ import annotations

import re
import unicodedata
from datetime import UTC, datetime

CVE_RE = re.compile(r"CVE[-\u2010-\u2015\u2212]?\d{4}[-\u2010-\u2015\u2212]?\d{4,}", re.I)
JACCARD_THRESHOLD = 0.72
STOPWORDS = frozenset(
    {
        "about",
        "after",
        "alert",
        "announces",
        "from",
        "have",
        "into",
        "more",
        "news",
        "over",
        "report",
        "reports",
        "security",
        "that",
        "their",
        "this",
        "update",
        "warns",
        "warning",
        "with",
    }
)
LEADING_PREFIX = re.compile(
    r"^(?:breaking|update|updated|re|fw|fwd)\s*[:\-]\s*",
    re.I,
)


def _normalize_cve(raw: str) -> str:
    return re.sub(r"[-\u2010-\u2015\u2212]", "-", raw.upper())


def extract_cves(title: str, excerpt: str = "") -> frozenset[str]:
    text = f"{title}\n{excerpt}"
    return frozenset(_normalize_cve(m.group(0)) for m in CVE_RE.finditer(text))


def normalize_title(title: str) -> str:
    value = unicodedata.normalize("NFKC", title).lower()
    value = LEADING_PREFIX.sub("", value.strip())
    value = re.sub(r"[^\w\s]+", " ", value, flags=re.UNICODE)
    tokens = [t for t in value.split() if t and t not in STOPWORDS]
    return " ".join(tokens)


def _content_tokens(title: str) -> set[str]:
    return {t for t in normalize_title(title).split() if len(t) >= 4 and t not in STOPWORDS}


def _jaccard(a: set[str], b: set[str]) -> float:
    if not a or not b:
        return 0.0
    inter = len(a & b)
    return inter / len(a | b)


def titles_near_duplicate(left: str, right: str) -> bool:
    norm_left, norm_right = normalize_title(left), normalize_title(right)
    if norm_left and norm_left == norm_right:
        return True
    tokens_left, tokens_right = _content_tokens(left), _content_tokens(right)
    shared = tokens_left & tokens_right
    if len(shared) < 2:
        return False
    return _jaccard(tokens_left, tokens_right) >= JACCARD_THRESHOLD


def should_cluster(left: dict, right: dict) -> bool:
    cves_left = extract_cves(left["title"], left.get("excerpt", ""))
    cves_right = extract_cves(right["title"], right.get("excerpt", ""))
    if cves_left & cves_right:
        return titles_near_duplicate(left["title"], right["title"])
    return titles_near_duplicate(left["title"], right["title"])


def _representative_title(members: list[dict]) -> str:
    def key(member: dict) -> tuple[int, datetime]:
        published = member.get("published_at")
        if not isinstance(published, datetime):
            published = datetime.min.replace(tzinfo=UTC)
        return (len(normalize_title(member["title"])), published)

    return max(members, key=key)["title"]


def cluster_title_digest_points(members: list[dict]) -> list[dict]:
    """One bullet per cluster; each member keeps its own citation in items."""
    if not members:
        return []
    parent = list(range(len(members)))

    def find(index: int) -> int:
        while parent[index] != index:
            parent[index] = parent[parent[index]]
            index = parent[index]
        return index

    def union(a: int, b: int) -> None:
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[rb] = ra

    for i in range(len(members)):
        for j in range(i + 1, len(members)):
            if should_cluster(members[i], members[j]):
                union(i, j)

    buckets: dict[int, list[dict]] = {}
    for index, member in enumerate(members):
        buckets.setdefault(find(index), []).append(member)

    clusters = list(buckets.values())

    def cluster_sort_key(group: list[dict]) -> datetime:
        times = [
            published for m in group if isinstance(published := m.get("published_at"), datetime)
        ]
        return max(times) if times else datetime.min.replace(tzinfo=UTC)

    clusters.sort(key=cluster_sort_key, reverse=True)

    points: list[dict] = []
    for group in clusters:
        sorted_group = sorted(group, key=lambda m: m["citation"])
        citations = [m["citation"] for m in sorted_group]
        evidence = [m.get("evidence_id") or f"ev{m['citation']}" for m in sorted_group]
        points.append(
            {
                "text": _representative_title(group),
                "citation_ids": [str(c) for c in citations],
                "evidence_ids": evidence,
            }
        )
    return points
