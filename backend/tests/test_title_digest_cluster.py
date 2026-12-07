"""Fixture tests for conservative title-only digest clustering."""

from datetime import UTC, datetime

from lantern.domain.digest_cluster import (
    cluster_title_digest_points,
    extract_cves,
    titles_near_duplicate,
)


def _member(
    citation: str,
    title: str,
    *,
    excerpt: str = "",
    urls: list[str] | None = None,
    published_at: datetime | None = None,
) -> dict:
    return {
        "citation": citation,
        "title": title,
        "excerpt": excerpt,
        "urls": urls or [f"https://example.org/{citation}"],
        "published_at": published_at or datetime(2026, 11, 2, 12, 0, tzinfo=UTC),
    }


def test_shared_cve_keeps_separate_bullets_when_titles_differ():
    left = _member("1", "Critical flaw in FooBar tracked as CVE-2024-1234")
    right = _member("2", "Patch Tuesday: CVE-2024-1234 actively exploited")
    points = cluster_title_digest_points([left, right])
    assert len(points) == 2
    assert {p["citation_ids"][0] for p in points} == {"1", "2"}


def test_windows_only_stays_separate():
    left = _member("1", "Windows update breaks networking")
    right = _member("2", "Windows security advisory for enterprise")
    points = cluster_title_digest_points([left, right])
    assert len(points) == 2


def test_near_duplicate_titles_merge():
    left = _member("1", "AcmeWidget remote code execution vulnerability disclosed")
    right = _member(
        "2",
        "Breaking: AcmeWidget remote code execution vulnerability disclosed today",
    )
    assert titles_near_duplicate(left["title"], right["title"])
    points = cluster_title_digest_points([left, right])
    assert len(points) == 1
    assert len(points[0]["citation_ids"]) == 2


def test_unrelated_titles_do_not_merge():
    left = _member("1", "Ransomware gang targets hospitals")
    right = _member("2", "New phishing kit mimics cloud login")
    points = cluster_title_digest_points([left, right])
    assert len(points) == 2


def test_cve_unicode_dash_normalized():
    assert extract_cves("Issue CVE\u20112024\u20119999 in library")


def test_cluster_order_newest_first():
    older = _member(
        "1",
        "Shared CVE-2024-7777 in product A",
        published_at=datetime(2026, 11, 2, 8, 0, tzinfo=UTC),
    )
    newer = _member(
        "2",
        "Vendor confirms CVE-2024-7777",
        published_at=datetime(2026, 11, 2, 14, 0, tzinfo=UTC),
    )
    solo = _member(
        "3",
        "Unrelated advisory on supply chain",
        published_at=datetime(2026, 11, 2, 16, 0, tzinfo=UTC),
    )
    points = cluster_title_digest_points([older, newer, solo])
    assert [p["citation_ids"] for p in points] == [["3"], ["2"], ["1"]]
