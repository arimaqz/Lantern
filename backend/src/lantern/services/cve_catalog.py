"""Install and maintain the NVD catalog source row."""

import uuid

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import insert as pg_insert

from lantern.db.schema import app_settings, now, sources
from lantern.domain.youtube import source_identity_key
from lantern.ingestion.nvd import NVD_CVE_API


def ensure_nvd_catalog_source(db) -> bool:
    """Ensure the NVD CVE API catalog source exists. Returns True if inserted."""
    row = db.scalar(sa.select(sources.c.id).where(sources.c.adapter_type == "nvd").limit(1))
    if row:
        return False
    db.execute(
        sources.insert().values(
            id=uuid.uuid4(),
            name="NVD Published CVE catalog",
            adapter_type="nvd",
            url=NVD_CVE_API,
            identity_key=source_identity_key(NVD_CVE_API, "nvd"),
            enabled=True,
            archived=False,
            config_version=1,
            interval_seconds=900,
            health="unverified",
            next_due_at=now(),
            failure_count=0,
            cve_mentions=False,
        )
    )
    return True


def nvd_source_row(db) -> dict | None:
    return (
        db.execute(
            sa.select(sources).where(sources.c.adapter_type == "nvd", sources.c.archived.is_(False))
        )
        .mappings()
        .first()
    )


KEV_HEALTH_KEY = "kev_catalog_health"


def touch_kev_catalog(db, *, health: str, error: str | None = None, success: bool = False) -> None:
    value: dict = {"health": health, "updated_at": now().isoformat()}
    if success:
        value.update(last_success_at=now().isoformat(), safe_error_code=None)
    elif error:
        value.update(safe_error_code=error)
    db.execute(
        pg_insert(app_settings)
        .values(key=KEV_HEALTH_KEY, value=value)
        .on_conflict_do_update(
            index_elements=[app_settings.c.key],
            set_={"value": value},
        )
    )


def touch_nvd_source(
    db, *, health: str, error: str | None = None, success: bool = False, attempted: bool = True
) -> None:
    row = nvd_source_row(db)
    if not row:
        return
    values: dict = {"last_attempt_at": now()}
    if success:
        values.update(
            health=health,
            last_success_at=now(),
            failure_count=0,
            safe_error_code=None,
        )
    elif error:
        values.update(
            health=health,
            safe_error_code=error,
            failure_count=row["failure_count"] + 1,
        )
    db.execute(sources.update().where(sources.c.id == row["id"]).values(**values))
