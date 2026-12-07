"""Personal story corrections move only the selected report."""

import uuid

from fastapi.testclient import TestClient

from lantern.db import engine
from lantern.db.schema import users
from lantern.ingestion.fetch import Response
from lantern.jobs.worker import run_once
from lantern.security.auth import hasher
from lantern.services.stories import groups
from tests.feed_fixtures import two_posts
from tests.test_reader import FEED


def _group(mapping, item_id: uuid.UUID) -> tuple[uuid.UUID, ...]:
    return mapping.get(item_id, (item_id,))


def _third_post(admin):
    known = {row["id"] for row in admin.get("/api/v1/items").json()["items"]}
    src = admin.post(
        "/api/v1/sources",
        json={
            "name": "Third fixture",
            "url": f"https://example.net/third-{uuid.uuid4().hex}",
        },
    ).json()
    admin.post(f"/api/v1/sources/{src['id']}/refresh")
    tag = uuid.uuid4().hex.encode()
    run_once(
        fetcher=lambda *_: Response(
            200,
            FEED.replace(b"report-1", b"report-third-" + tag).replace(
                b"https://example.org/report-1", b"https://example.net/report-third-" + tag
            ),
            {},
        )
    )
    return next(row for row in admin.get("/api/v1/items").json()["items"] if row["id"] not in known)


def test_story_merge_moves_only_selected_report(admin):
    one, two = two_posts(admin)
    one_id = uuid.UUID(one["id"])
    two_id = uuid.UUID(two["id"])
    three = _third_post(admin)
    three_id = uuid.UUID(three["id"])
    owner = uuid.UUID(admin.get("/api/v1/auth/me").json()["id"])

    rel = admin.post(
        "/api/v1/relationships",
        json={"left_id": one["id"], "right_id": two["id"], "relationship": "same_event"},
    )
    assert rel.status_code == 200
    before = groups(owner)
    assert len(_group(before, one_id)) == 2
    assert _group(before, one_id) == _group(before, two_id)

    moved = admin.post(
        "/api/v1/story-corrections/merge",
        json={"item_id": one["id"], "anchor_item_id": three["id"]},
    )
    assert moved.status_code == 204
    after = groups(owner)
    assert _group(after, two_id) == (two_id,)
    assert set(_group(after, one_id)) == {one_id, three_id}
    assert _group(after, two_id) == (two_id,)

    admin.delete(f"/api/v1/story-corrections/{one['id']}")
    undone = groups(owner)
    assert _group(undone, one_id) == _group(undone, two_id)
    assert len(_group(undone, one_id)) == 2
    assert _group(undone, three_id) == (three_id,)


def test_story_merge_cross_user_isolated(admin):
    one, two = two_posts(admin)
    one_id = uuid.UUID(one["id"])
    two_id = uuid.UUID(two["id"])
    owner = uuid.UUID(admin.get("/api/v1/auth/me").json()["id"])
    admin.post(
        "/api/v1/relationships",
        json={"left_id": one["id"], "right_id": two["id"], "relationship": "same_event"},
    )
    admin.post(
        "/api/v1/story-corrections/merge",
        json={"item_id": one["id"], "anchor_item_id": two["id"]},
    )
    merged = groups(owner)
    assert len(_group(merged, one_id)) == 2
    assert set(_group(merged, one_id)) == {one_id, two_id}

    password = "synthetic-test-password-only-2"
    with engine().begin() as db:
        db.execute(
            users.insert().values(
                username="reader_story",
                password_hash=hasher.hash(password),
                role="reader",
            )
        )
    from lantern.api.main import app
    from lantern.config import settings

    with TestClient(
        app, base_url=__import__("os").environ.get("LANTERN_ORIGIN", "http://127.0.0.1:8080")
    ) as reader_client:
        reader_client.headers["origin"] = settings().origin
        login = reader_client.post(
            "/api/v1/auth/login", json={"username": "reader_story", "password": password}
        )
        assert login.status_code == 200
        reader_client.headers["x-csrf-token"] = login.json()["csrf_token"]
        other_id = uuid.UUID(reader_client.get("/api/v1/auth/me").json()["id"])
        other_map = groups(other_id)
        assert _group(other_map, one_id) == (one_id,)


def test_story_merge_in_cluster_keeps_other_siblings(admin):
    one, two = two_posts(admin)
    one_id = uuid.UUID(one["id"])
    two_id = uuid.UUID(two["id"])
    three = _third_post(admin)
    three_id = uuid.UUID(three["id"])
    owner = uuid.UUID(admin.get("/api/v1/auth/me").json()["id"])
    for left, right in ((one, two), (two, three), (one, three)):
        admin.post(
            "/api/v1/relationships",
            json={"left_id": left["id"], "right_id": right["id"], "relationship": "same_event"},
        )
    before = groups(owner)
    assert len(_group(before, one_id)) == 3
    admin.post(
        "/api/v1/story-corrections/merge",
        json={"item_id": two["id"], "anchor_item_id": three["id"]},
    )
    after = groups(owner)
    expected = {one_id, two_id, three_id}
    assert set(_group(after, one_id)) == expected
    assert set(_group(after, two_id)) == expected
    assert set(_group(after, three_id)) == expected


def test_story_merge_chain_order_independent(admin):
    one, two = two_posts(admin)
    one_id = uuid.UUID(one["id"])
    two_id = uuid.UUID(two["id"])
    anchor = _third_post(admin)
    anchor_id = uuid.UUID(anchor["id"])
    owner = uuid.UUID(admin.get("/api/v1/auth/me").json()["id"])
    admin.post(
        "/api/v1/relationships",
        json={"left_id": one["id"], "right_id": two["id"], "relationship": "same_event"},
    )

    def run(ordered: bool):
        with engine().begin() as db:
            from lantern.db.schema import user_story_merges

            db.execute(user_story_merges.delete())
        if ordered:
            admin.post(
                "/api/v1/story-corrections/merge",
                json={"item_id": two["id"], "anchor_item_id": anchor["id"]},
            )
            admin.post(
                "/api/v1/story-corrections/merge",
                json={"item_id": one["id"], "anchor_item_id": two["id"]},
            )
        else:
            admin.post(
                "/api/v1/story-corrections/merge",
                json={"item_id": one["id"], "anchor_item_id": two["id"]},
            )
            admin.post(
                "/api/v1/story-corrections/merge",
                json={"item_id": two["id"], "anchor_item_id": anchor["id"]},
            )
        return groups(owner)

    first = run(True)
    second = run(False)
    for merged in (first, second):
        assert set(_group(merged, one_id)) == {one_id, two_id, anchor_id}
        assert set(_group(merged, two_id)) == {one_id, two_id, anchor_id}


def test_story_solo_splits_group(admin):
    one, two = two_posts(admin)
    one_id = uuid.UUID(one["id"])
    two_id = uuid.UUID(two["id"])
    owner = uuid.UUID(admin.get("/api/v1/auth/me").json()["id"])
    rel = admin.post(
        "/api/v1/relationships",
        json={"left_id": one["id"], "right_id": two["id"], "relationship": "same_event"},
    )
    assert rel.status_code == 200
    solo = admin.post("/api/v1/story-corrections/solo", json={"item_id": one["id"]})
    assert solo.status_code == 204
    after = groups(owner)
    assert _group(after, one_id) == (one_id,)
    assert _group(after, two_id) == (two_id,)
