from datetime import UTC, datetime, timedelta

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import insert

from lantern.db import engine
from lantern.db.schema import briefing_schedules, items, jobs, now
from lantern.domain.schedules import digest_window_start, next_slot
from lantern.ingestion.fetch import Response
from lantern.jobs.digests import queue_due
from lantern.jobs.worker import run_once


def test_digest_window_daily_uses_calendar_day_not_timedelta():
    from zoneinfo import ZoneInfo

    end = datetime(2026, 11, 2, 13, 30, tzinfo=ZoneInfo("America/New_York"))
    start = digest_window_start(end, "daily")
    expected = datetime(2026, 11, 1, 13, 30, tzinfo=ZoneInfo("America/New_York")).astimezone(UTC)
    assert start == expected


def test_digest_window_spring_forward_has_no_gap():
    from zoneinfo import ZoneInfo

    end = datetime(2026, 3, 9, 7, 30, tzinfo=ZoneInfo("America/New_York"))
    start = digest_window_start(end, "daily")
    prior_end = datetime(2026, 3, 8, 7, 30, tzinfo=ZoneInfo("America/New_York")).astimezone(UTC)
    assert start == prior_end


def test_digest_window_fall_back_covers_ambiguous_hour_once():
    from zoneinfo import ZoneInfo

    end = datetime(2026, 11, 2, 1, 30, fold=0, tzinfo=ZoneInfo("America/New_York"))
    start = digest_window_start(end, "daily")
    prior = datetime(2026, 11, 1, 1, 30, fold=0, tzinfo=ZoneInfo("America/New_York")).astimezone(
        UTC
    )
    assert start == prior


def test_spring_gap_uses_next_valid_instant():
    after = datetime(2026, 3, 7, 8, tzinfo=UTC)
    assert next_slot(after, "America/New_York", 2, 30, "daily") == datetime(
        2026, 3, 8, 7, tzinfo=UTC
    )


def test_fall_overlap_uses_first_occurrence_only():
    after = datetime(2026, 10, 31, 8, tzinfo=UTC)
    first = next_slot(after, "America/New_York", 1, 30, "daily")
    assert first == datetime(2026, 11, 1, 5, 30, tzinfo=UTC)
    assert next_slot(first, "America/New_York", 1, 30, "daily") == datetime(
        2026, 11, 2, 6, 30, tzinfo=UTC
    )


def test_weekly_is_monday_in_user_timezone():
    result = next_slot(datetime(2026, 10, 29, tzinfo=UTC), "Asia/Tehran", 9, 0, "weekly")
    assert result == datetime(2026, 11, 2, 5, 30, tzinfo=UTC)


def test_disabling_schedule_finishes_queued_briefing_jobs(admin):
    created = admin.post(
        "/api/v1/briefing-schedules",
        json={"frequency": "daily", "timezone": "UTC", "hour": 8, "minute": 0},
    )
    schedule_id = created.json()["id"]
    with engine().begin() as db:
        owner_id = db.scalar(
            sa.select(briefing_schedules.c.owner_id).where(briefing_schedules.c.id == schedule_id)
        )
        job_id = db.scalar(
            insert(jobs)
            .values(
                kind="briefing",
                schedule_id=schedule_id,
                owner_id=owner_id,
                status="queued",
                run_after=now(),
                idempotency_key="schedule-disable-test",
                lease_expires_at=now() + timedelta(minutes=10),
            )
            .returning(jobs.c.id)
        )
    disable = admin.patch(f"/api/v1/briefing-schedules/{schedule_id}", json={"enabled": False})
    assert disable.status_code == 200
    with engine().connect() as db:
        row = db.execute(sa.select(jobs).where(jobs.c.id == job_id)).mappings().one()
    assert row["status"] == "cancelled"
    assert row["finished_at"] is not None
    assert row["lease_expires_at"] is None


def test_scheduled_digest_is_durable_and_not_replayed(admin):
    result = admin.post(
        "/api/v1/briefing-schedules",
        json={"frequency": "daily", "timezone": "Asia/Tehran", "hour": 9, "minute": 0},
    )
    assert result.status_code == 201, result.text
    identity = result.json()["id"]
    with engine().begin() as db:
        db.execute(
            briefing_schedules.update()
            .where(briefing_schedules.c.id == identity)
            .values(next_due_at=now() - timedelta(minutes=1))
        )
    assert queue_due() == 1
    assert queue_due() == 0
    assert run_once("briefing")
    assert not run_once("briefing")
    assert len(admin.get("/api/v1/briefings").json()) == 1
    assert (
        admin.patch(f"/api/v1/briefing-schedules/{identity}", json={"enabled": False}).status_code
        == 200
    )


def test_preview_does_not_persist_items(admin):
    result = admin.post(
        "/api/v1/source-previews", json={"name": "Preview", "url": "https://example.org/feed"}
    )
    assert result.status_code == 202
    run_once(
        "preview",
        fetcher=lambda *_: Response(
            200,
            b"<rss><channel><item><title>Preview title</title><link>https://example.org/report</link></item></channel></rss>",
            {},
        ),
    )
    job = admin.get("/api/v1/jobs/" + result.json()["id"]).json()
    assert job["status"] == "succeeded"
    assert job["result"]["items"][0]["title"] == "Preview title"
    with engine().connect() as db:
        assert db.scalar(sa.select(sa.func.count()).select_from(items)) == 0
        assert db.scalar(sa.select(sa.func.count()).select_from(jobs)) == 1
