"""CISA Known Exploited Vulnerabilities catalog normalization."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import UTC, date, datetime

from lantern.domain.content import PolicyError
from lantern.domain.cve import normalize_cve_id

KEV_CATALOG_PAGE = "https://www.cisa.gov/known-exploited-vulnerabilities-catalog"
_CATALOG_VERSION = re.compile(r"^\d{4}\.\d{2}\.\d{2}$")


@dataclass(frozen=True)
class KevRecord:
    cve_id: str
    date_added: date
    due_date: date | None
    required_action: str
    ransomware_use: str | None
    vendor_project: str | None
    product: str | None
    vulnerability_name: str | None
    short_description: str
    source_url: str


@dataclass(frozen=True)
class KevSnapshot:
    catalog_version: str
    date_released: datetime
    count: int
    records: tuple[KevRecord, ...]


def kev_source_url(cve_id: str) -> str:
    return f"{KEV_CATALOG_PAGE}?search={normalize_cve_id(cve_id)}"


def _parse_catalog_version(value: str) -> tuple[int, int, int]:
    cleaned = value.strip()
    if not _CATALOG_VERSION.match(cleaned):
        raise PolicyError("invalid_kev_catalog_version")
    year, month, day = (int(part) for part in cleaned.split("."))
    return year, month, day


def _parse_date_added(value: str) -> date:
    text = value.strip()
    try:
        return date.fromisoformat(text)
    except ValueError as exc:
        raise PolicyError("invalid_kev_date") from exc


def _parse_due_date(value: str | None) -> date | None:
    if not value or not str(value).strip():
        return None
    try:
        return date.fromisoformat(str(value).strip())
    except ValueError as exc:
        raise PolicyError("invalid_kev_date") from exc


def _parse_released(value: str) -> datetime:
    text = value.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError as exc:
        raise PolicyError("invalid_kev_catalog_version") from exc
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


def _ransomware(value: str | None) -> str | None:
    if value is None or not str(value).strip():
        return None
    mapped = str(value).strip().lower()
    if mapped == "known":
        return "known"
    if mapped == "unknown":
        return "unknown"
    raise PolicyError("invalid_kev_record")


def snapshot_is_newer(
    *,
    catalog_version: str,
    date_released: datetime,
    previous_version: str | None,
    previous_released: str | None,
) -> bool:
    if not previous_version and not previous_released:
        return True
    try:
        incoming = _parse_catalog_version(catalog_version)
    except PolicyError:
        return False
    if previous_version:
        try:
            stored = _parse_catalog_version(previous_version)
        except PolicyError:
            return True
        if incoming != stored:
            return incoming > stored
    if previous_released:
        try:
            stored_dt = _parse_released(previous_released)
        except PolicyError:
            return True
        return date_released >= stored_dt
    return True


def parse_kev_snapshot(payload: dict) -> KevSnapshot:
    if not isinstance(payload, dict):
        raise PolicyError("invalid_kev_snapshot")
    catalog_version = payload.get("catalogVersion")
    date_released = payload.get("dateReleased")
    count = payload.get("count")
    vulnerabilities = payload.get("vulnerabilities")
    if (
        not isinstance(catalog_version, str)
        or not isinstance(date_released, str)
        or type(count) is not int
        or count < 0
        or not isinstance(vulnerabilities, list)
    ):
        raise PolicyError("invalid_kev_snapshot")
    _parse_catalog_version(catalog_version)
    released = _parse_released(date_released)
    if count != len(vulnerabilities):
        raise PolicyError("invalid_kev_snapshot")
    records: list[KevRecord] = []
    seen: set[str] = set()
    for row in vulnerabilities:
        if not isinstance(row, dict):
            raise PolicyError("invalid_kev_record")
        try:
            cve_id = normalize_cve_id(str(row.get("cveID", "")))
        except PolicyError as exc:
            raise PolicyError("invalid_kev_record") from exc
        if cve_id in seen:
            raise PolicyError("invalid_kev_record")
        seen.add(cve_id)
        date_added_raw = row.get("dateAdded")
        action = row.get("requiredAction")
        description = row.get("shortDescription") or row.get("vulnerabilityName")
        if not isinstance(date_added_raw, str) or not isinstance(action, str):
            raise PolicyError("invalid_kev_record")
        if not isinstance(description, str) or not description.strip():
            raise PolicyError("invalid_kev_record")
        required_action = " ".join(action.split())[:4000]
        short_description = " ".join(description.split())[:4000]
        records.append(
            KevRecord(
                cve_id=cve_id,
                date_added=_parse_date_added(date_added_raw),
                due_date=_parse_due_date(row.get("dueDate")),
                required_action=required_action,
                ransomware_use=_ransomware(row.get("knownRansomwareCampaignUse")),
                vendor_project=(
                    str(row["vendorProject"]).strip()[:500]
                    if isinstance(row.get("vendorProject"), str)
                    else None
                ),
                product=(
                    str(row["product"]).strip()[:500]
                    if isinstance(row.get("product"), str)
                    else None
                ),
                vulnerability_name=(
                    str(row["vulnerabilityName"]).strip()[:500]
                    if isinstance(row.get("vulnerabilityName"), str)
                    else None
                ),
                short_description=short_description,
                source_url=kev_source_url(cve_id),
            )
        )
    return KevSnapshot(
        catalog_version=catalog_version,
        date_released=released,
        count=count,
        records=tuple(records),
    )
