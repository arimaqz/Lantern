import uuid
from datetime import timedelta

from lantern.db import engine
from lantern.db.schema import jobs, now


def test_job_list_shows_active_daily_summary(admin):
    owner = admin.get("/api/v1/auth/me").json()["id"]
    with engine().begin() as db:
        job_id = db.scalar(
            jobs.insert()
            .values(
                kind="daily_summary",
                owner_id=owner,
                status="queued",
                run_after=now(),
                idempotency_key=str(uuid.uuid4()),
            )
            .returning(jobs.c.id)
        )
    payload = admin.get("/api/v1/jobs?active=false&recent=true").json()
    assert any(row["id"] == str(job_id) for row in payload["active"])
    cancel = admin.post(f"/api/v1/jobs/{job_id}/cancel")
    assert cancel.status_code == 200
    assert cancel.json()["status"] == "cancelled"


def test_finished_daily_summary_lists_in_recent(admin):
    owner = admin.get("/api/v1/auth/me").json()["id"]
    finished = now()
    with engine().begin() as db:
        job_id = db.scalar(
            jobs.insert()
            .values(
                kind="daily_summary",
                owner_id=owner,
                status="succeeded",
                run_after=finished - timedelta(minutes=2),
                finished_at=finished,
                idempotency_key=str(uuid.uuid4()),
                result={"briefing_id": str(uuid.uuid4())},
            )
            .returning(jobs.c.id)
        )
    payload = admin.get("/api/v1/jobs?active=false&recent=true").json()
    assert any(row["id"] == str(job_id) for row in payload["recent"])


def test_should_abort_job_after_cancel(admin):
    from lantern.jobs.cancellation import should_abort_job

    owner = admin.get("/api/v1/auth/me").json()["id"]
    with engine().begin() as db:
        row = db.execute(
            jobs.insert()
            .values(
                kind="daily_summary",
                owner_id=owner,
                status="running",
                fence=3,
                run_after=now(),
                idempotency_key=str(uuid.uuid4()),
                lease_expires_at=now() + timedelta(seconds=120),
            )
            .returning(jobs.c.id, jobs.c.fence)
        ).first()
        job = {"id": row[0], "fence": row[1]}
    assert not should_abort_job(job)
    stopped = admin.post(f"/api/v1/jobs/{job['id']}/cancel")
    assert stopped.status_code == 200
    assert should_abort_job(job)


def test_cancel_ai_summary_not_ingest(admin):
    owner = admin.get("/api/v1/auth/me").json()["id"]
    with engine().begin() as db:
        ingest_id = db.scalar(
            jobs.insert()
            .values(
                kind="ingest",
                status="queued",
                run_after=now(),
                idempotency_key=str(uuid.uuid4()),
            )
            .returning(jobs.c.id)
        )
        summary_id = db.scalar(
            jobs.insert()
            .values(
                kind="summary",
                owner_id=owner,
                status="queued",
                run_after=now() - timedelta(seconds=1),
                idempotency_key=str(uuid.uuid4()),
            )
            .returning(jobs.c.id)
        )
    assert admin.post(f"/api/v1/jobs/{ingest_id}/cancel").status_code == 404
    stopped = admin.post(f"/api/v1/jobs/{summary_id}/cancel")
    assert stopped.status_code == 200
    assert stopped.json()["status"] == "cancelled"


def test_dismiss_job_and_clear_recent(admin):
    owner = admin.get("/api/v1/auth/me").json()["id"]
    finished = now()
    with engine().begin() as db:
        kept = db.scalar(
            jobs.insert()
            .values(
                kind="summary",
                owner_id=owner,
                status="succeeded",
                run_after=finished - timedelta(minutes=1),
                finished_at=finished,
                idempotency_key=str(uuid.uuid4()),
            )
            .returning(jobs.c.id)
        )
        dropped = db.scalar(
            jobs.insert()
            .values(
                kind="daily_summary",
                owner_id=owner,
                status="failed",
                safe_error_code="ai_timeout",
                run_after=finished - timedelta(minutes=2),
                finished_at=finished,
                idempotency_key=str(uuid.uuid4()),
            )
            .returning(jobs.c.id)
        )
    listed = admin.get("/api/v1/jobs?active=false&recent=true").json()
    assert {row["id"] for row in listed["recent"]} >= {str(kept), str(dropped)}
    assert admin.post(f"/api/v1/jobs/{dropped}/dismiss").status_code == 204
    after_one = admin.get("/api/v1/jobs?active=false&recent=true").json()
    recent_ids = {row["id"] for row in after_one["recent"]}
    assert str(dropped) not in recent_ids
    assert str(kept) in recent_ids
    assert admin.post("/api/v1/jobs/dismiss-recent").status_code == 204
    assert admin.get("/api/v1/jobs?active=false&recent=true").json()["recent"] == []
