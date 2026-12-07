import json
import uuid
from datetime import timedelta

from lantern.db import engine
from lantern.db.schema import items, jobs, now
from lantern.jobs.worker import claim, claim_ai


def test_ai_work_waits_in_one_queue(admin):
    owner = admin.get("/api/v1/auth/me").json()["id"]
    other = admin.post(
        "/api/v1/users",
        json={
            "username": "reader",
            "password": "synthetic-test-password-only",
            "role": "reader",
            "display_name": "Reader",
        },
    )
    assert other.status_code == 201, other.text
    other_id = other.json()["id"]
    with engine().begin() as db:
        visible = db.scalar(
            items.insert()
            .values(
                canonical_url="https://example.org/visible",
                title="Visible report",
                text="Synthetic visible report.",
                content_hash="visible-hash",
                first_seen_at=now(),
                published_at=now(),
                last_seen_at=now(),
            )
            .returning(items.c.id)
        )
        hidden = db.scalar(
            items.insert()
            .values(
                canonical_url="https://example.org/hidden",
                title="Hidden report",
                text="Synthetic hidden report.",
                content_hash="hidden-hash",
                first_seen_at=now(),
                published_at=now(),
                last_seen_at=now(),
            )
            .returning(items.c.id)
        )
        current = now()
        db.execute(
            jobs.insert().values(
                kind="daily_summary",
                owner_id=owner,
                status="queued",
                run_after=current - timedelta(seconds=3),
                idempotency_key=str(uuid.uuid4()),
            )
        )
        db.execute(
            jobs.insert().values(
                kind="summary",
                owner_id=other_id,
                item_id=hidden,
                status="queued",
                run_after=current - timedelta(seconds=2),
                idempotency_key=str(uuid.uuid4()),
            )
        )
        db.execute(
            jobs.insert().values(
                kind="summary",
                owner_id=owner,
                item_id=visible,
                status="queued",
                run_after=current - timedelta(seconds=1),
                idempotency_key=str(uuid.uuid4()),
            )
        )
    queued = admin.get("/api/v1/ai/queue")
    assert queued.status_code == 200, queued.text
    body = queued.json()
    assert body["depth"] == 3
    assert [item["position"] for item in body["yours"]] == [1, 3]
    assert body["yours"][0]["label"] == "Today's summary"
    assert body["yours"][0]["ahead"] == 0
    assert body["yours"][1]["label"] == "Report summary: Visible report"
    assert body["yours"][1]["ahead"] == 2
    assert body["yours"][1]["item_id"] == str(visible)
    rendered = json.dumps(body)
    assert "Hidden report" not in rendered
    first = claim_ai()
    assert first is not None and first["kind"] == "daily_summary"
    assert claim_ai() is None
    assert claim("summary") is None
    with engine().begin() as db:
        db.execute(jobs.update().where(jobs.c.id == first["id"]).values(status="succeeded"))
    second = claim_ai()
    assert second is not None and second["owner_id"] is not None
    assert str(second["item_id"]) == str(hidden)
