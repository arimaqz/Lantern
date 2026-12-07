"""Pause background workers during privileged database maintenance."""

from contextlib import contextmanager

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import insert

from lantern.db.schema import app_settings, now

FENCE_KEY = "maintenance_fence"
RESTORE_LOCK = 450731130


class RestoreBusy(ValueError):
    pass


@contextmanager
def restore_lock(database):
    with database.connect().execution_options(isolation_level="AUTOCOMMIT") as connection:
        if not connection.scalar(
            sa.text("SELECT pg_try_advisory_lock(:key)"), {"key": RESTORE_LOCK}
        ):
            raise RestoreBusy("A restore is already in progress")
        try:
            yield
        finally:
            try:
                connection.execute(
                    sa.text("SELECT pg_advisory_unlock(:key)"), {"key": RESTORE_LOCK}
                )
            except Exception:
                connection.invalidate()
                raise


def _value(row) -> dict:
    return dict(row) if isinstance(row, dict) else {}


def is_active(db) -> bool:
    if not db.scalar(
        sa.text("SELECT pg_try_advisory_xact_lock_shared(:key)"), {"key": RESTORE_LOCK}
    ):
        return True
    row = db.scalar(sa.select(app_settings.c.value).where(app_settings.c.key == FENCE_KEY))
    return bool(_value(row).get("active"))


def begin(db, reason: str) -> None:
    db.execute(
        insert(app_settings)
        .values(
            key=FENCE_KEY,
            value={"active": True, "reason": reason, "started_at": now().isoformat()},
        )
        .on_conflict_do_update(
            index_elements=[app_settings.c.key],
            set_={
                "value": {
                    "active": True,
                    "reason": reason,
                    "started_at": now().isoformat(),
                }
            },
        )
    )


def end(db) -> None:
    db.execute(
        insert(app_settings)
        .values(key=FENCE_KEY, value={"active": False})
        .on_conflict_do_update(
            index_elements=[app_settings.c.key],
            set_={"value": {"active": False}},
        )
    )
