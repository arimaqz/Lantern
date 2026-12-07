import sqlalchemy as sa

from lantern.db import engine
from lantern.db.schema import jobs


def test_remove_source_hides_from_list_and_fences_jobs(admin):
    created = admin.post(
        "/api/v1/sources",
        json={"name": "Remove me", "adapter_type": "rss", "url": "https://example.com/feed.xml"},
    )
    assert created.status_code == 201
    body = created.json()
    source_id = body["id"]
    verify = admin.post(f"/api/v1/sources/{source_id}/verify")
    assert verify.status_code == 202
    removed = admin.post(
        f"/api/v1/sources/{source_id}/remove",
        json={"config_version": body["config_version"], "confirm": "REMOVE"},
    )
    assert removed.status_code == 200
    assert removed.json()["archived"] is True
    assert removed.json()["enabled"] is False
    names = {s["name"] for s in admin.get("/api/v1/sources").json()}
    assert "Remove me" not in names
    with engine().connect() as db:
        active_jobs = db.scalar(
            sa.select(sa.func.count())
            .select_from(jobs)
            .where(
                jobs.c.source_id == source_id,
                jobs.c.status.in_(["queued", "running"]),
            )
        )
        assert active_jobs == 0


def test_restore_removed_source_by_url(admin):
    created = admin.post(
        "/api/v1/sources",
        json={"name": "Restore", "adapter_type": "rss", "url": "https://example.org/rss"},
    )
    row = created.json()
    admin.post(
        f"/api/v1/sources/{row['id']}/remove",
        json={"config_version": row["config_version"], "confirm": "REMOVE"},
    )
    restored = admin.post(
        "/api/v1/sources",
        json={"name": "Restore again", "adapter_type": "rss", "url": "https://example.org/rss"},
    )
    assert restored.status_code == 201
    body = restored.json()
    assert body["id"] == row["id"]
    assert body["archived"] is False
    assert body["name"] == "Restore again"
