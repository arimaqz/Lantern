"""Aggregated sync/freshness for CVE catalog feeds (NVD, CISA KEV, future sources)."""

from __future__ import annotations

from dataclasses import dataclass

import sqlalchemy as sa

from lantern.db import engine
from lantern.db.schema import app_settings, cisa_kev, cves
from lantern.jobs.cve_sync import CHECKPOINT_KEY
from lantern.jobs.kev_sync import CHECKPOINT_KEY as KEV_CHECKPOINT_KEY
from lantern.services.cve_catalog import KEV_HEALTH_KEY, nvd_source_row


@dataclass(frozen=True)
class CatalogSourceSpec:
    id: str
    label: str
    total_label: str


CATALOG_SOURCE_SPECS: tuple[CatalogSourceSpec, ...] = (
    CatalogSourceSpec("nvd", "NVD", "NVD records"),
    CatalogSourceSpec("kev", "CISA KEV", "CISA KEV entries"),
)


def _nvd_status(db) -> dict:
    checkpoint = dict(
        db.execute(
            sa.select(app_settings.c.value).where(app_settings.c.key == CHECKPOINT_KEY)
        ).scalar_one_or_none()
        or {}
    )
    row = nvd_source_row(db)
    total = db.scalar(sa.select(sa.func.count()).select_from(cves)) or 0
    error = checkpoint.get("last_error") or (row or {}).get("safe_error_code")
    last = checkpoint.get("last_success_at")
    if row and row.get("last_success_at"):
        last = last or row["last_success_at"].isoformat()
    health = (row or {}).get("health", "unverified")
    return {
        "id": "nvd",
        "label": "NVD",
        "total_label": "NVD records",
        "total": total,
        "health": health,
        "safe_error_code": error,
        "last_success_at": last,
        "checkpoint": checkpoint,
    }


def _kev_status(db) -> dict:
    checkpoint = dict(
        db.execute(
            sa.select(app_settings.c.value).where(app_settings.c.key == KEV_CHECKPOINT_KEY)
        ).scalar_one_or_none()
        or {}
    )
    health_row = dict(
        db.execute(
            sa.select(app_settings.c.value).where(app_settings.c.key == KEV_HEALTH_KEY)
        ).scalar_one_or_none()
        or {}
    )
    total = db.scalar(sa.select(sa.func.count()).select_from(cisa_kev)) or 0
    error = health_row.get("safe_error_code") or checkpoint.get("last_error")
    last = health_row.get("last_success_at") or checkpoint.get("last_success_at")
    return {
        "id": "kev",
        "label": "CISA KEV",
        "total_label": "CISA KEV entries",
        "total": total,
        "health": health_row.get("health", "unverified"),
        "safe_error_code": error,
        "last_success_at": last,
        "checkpoint": checkpoint,
    }


_BUILDERS = {
    "nvd": _nvd_status,
    "kev": _kev_status,
}


def catalog_sync_status() -> dict:
    with engine().connect() as db:
        sources = [_BUILDERS[spec.id](db) for spec in CATALOG_SOURCE_SPECS]
    nvd = next(s for s in sources if s["id"] == "nvd")
    kev = next(s for s in sources if s["id"] == "kev")
    return {
        "sources": sources,
        "total": nvd["total"],
        "checkpoint": nvd["checkpoint"],
        "kev": {
            "total": kev["total"],
            "checkpoint": kev["checkpoint"],
            "health": kev["health"],
            "safe_error_code": kev["safe_error_code"],
            "last_success_at": kev["last_success_at"],
        },
    }
