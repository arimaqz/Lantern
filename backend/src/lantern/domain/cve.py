"""CVE identity, severity mapping, and NVD record normalization."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Literal

from lantern.domain.content import PolicyError

Severity = Literal["critical", "high", "medium", "low", "unknown"]

VALID_CVE_ID = re.compile(r"^CVE-\d{4}-\d{4,}$", re.I)

NVD_DETAIL = "https://nvd.nist.gov/vuln/detail/"
NVD_CVE_API = "https://services.nvd.nist.gov/rest/json/cves/2.0"


def normalize_cve_id(value: str) -> str:
    cleaned = re.sub(r"[-\u2010-\u2015\u2212]", "-", value.strip().upper())
    if not VALID_CVE_ID.match(cleaned):
        raise PolicyError("invalid_cve_id")
    return cleaned


def nvd_detail_url(cve_id: str) -> str:
    return NVD_DETAIL + normalize_cve_id(cve_id)


def cve_headline(summary: str, *, limit: int = 160) -> str | None:
    """Short list title from the English NVD description when one exists."""
    text = " ".join(summary.split())
    if not text:
        return None
    sentence = re.split(r"(?<=[.!?])\s+", text, maxsplit=1)[0].strip()
    if not sentence:
        return None
    if len(sentence) <= limit:
        return sentence
    cut = sentence[: limit - 1].rstrip()
    space = cut.rfind(" ")
    if space > limit // 2:
        cut = cut[:space]
    return cut + "…"


def _parse_time(value: str | None) -> datetime | None:
    if not value:
        return None
    text = value.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    elif "T" in text and "+" not in text and text.count("-") <= 2:
        # NVD publication/modified timestamps are UTC without a suffix.
        text = text + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


def severity_from_score(score: float | None) -> Severity:
    if score is None:
        return "unknown"
    if score >= 9.0:
        return "critical"
    if score >= 7.0:
        return "high"
    if score >= 4.0:
        return "medium"
    if score >= 0.1:
        return "low"
    return "unknown"


def _map_label(label: str | None, score: float | None) -> Severity:
    if label:
        mapped = label.strip().lower()
        if mapped in {"critical", "high", "medium", "low"}:
            return mapped  # type: ignore[return-value]
    return severity_from_score(score)


@dataclass(frozen=True)
class CveRecord:
    cve_id: str
    published_at: datetime
    modified_at: datetime
    summary: str
    severity: Severity
    cvss_score: float | None
    cvss_version: str | None
    nvd_url: str


def _english_description(descriptions: list[dict]) -> str:
    for row in descriptions or []:
        if row.get("lang") == "en" and row.get("value"):
            return str(row["value"]).strip()[:8000]
    for row in descriptions or []:
        if row.get("value"):
            return str(row["value"]).strip()[:8000]
    return ""


def _best_cvss(metrics: dict) -> tuple[float | None, str | None, Severity]:
    for key, version in (
        ("cvssMetricV31", "3.1"),
        ("cvssMetricV30", "3.0"),
        ("cvssMetricV2", "2.0"),
    ):
        bucket = metrics.get(key) if metrics else None
        if not bucket:
            continue
        primary = next((m for m in bucket if m.get("type") == "Primary"), bucket[0])
        data = primary.get("cvssData") or {}
        score = data.get("baseScore")
        try:
            numeric = float(score) if score is not None else None
        except (TypeError, ValueError):
            numeric = None
        label = data.get("baseSeverity")
        return numeric, version, _map_label(label, numeric)
    return None, None, "unknown"


def parse_nvd_vulnerability(wrapper: dict) -> CveRecord | None:
    cve = wrapper.get("cve") or {}
    try:
        cve_id = normalize_cve_id(str(cve.get("id", "")))
    except PolicyError:
        return None
    published = _parse_time(cve.get("published"))
    modified = _parse_time(cve.get("lastModified"))
    if not published or not modified:
        return None
    summary = _english_description(cve.get("descriptions") or [])
    if not summary:
        return None
    score, version, severity = _best_cvss(cve.get("metrics") or {})
    return CveRecord(
        cve_id=cve_id,
        published_at=published,
        modified_at=modified,
        summary=summary,
        severity=severity,
        cvss_score=score,
        cvss_version=version,
        nvd_url=nvd_detail_url(cve_id),
    )
