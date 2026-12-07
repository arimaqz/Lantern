"""Tests for six reader improvements (fixture-backed)."""

from uuid import uuid4

from lantern.domain.content import PolicyError
from lantern.domain.opml import parse_opml
from lantern.security.auth import hasher


def _opml_fixture() -> bytes:
    return (
        b'<?xml version="1.0"?><opml version="2.0"><body>'
        b'<outline text="News"><outline text="Feed" xmlUrl="https://example.org/rss.xml" title="Unicode test"/></outline>'
        b"</body></opml>"
    )


def test_opml_parse_roundtrip():
    feeds = parse_opml(_opml_fixture())
    assert feeds[0].url.endswith("/rss.xml")
    assert feeds[0].folder_path == ("News",)


def test_opml_rejects_dtd():
    try:
        parse_opml(b"<!DOCTYPE foo><opml></opml>")
        raise AssertionError("expected PolicyError")
    except PolicyError as exc:
        assert exc.args[0] == "opml_dtd_forbidden"


def test_source_runs_admin_only(client, admin):
    src = admin.post(
        "/api/v1/sources", json={"name": "Runs", "url": "https://example.org/r-" + uuid4().hex}
    ).json()
    assert admin.get(f"/api/v1/sources/{src['id']}/runs").status_code == 200
    body = admin.get(f"/api/v1/sources/{src['id']}/runs").json()
    assert "runs" in body and "status" in body

    password = "synthetic-test-password-only-2"
    from lantern.db import engine
    from lantern.db.schema import users

    with engine().begin() as db:
        db.execute(
            users.insert().values(
                username="reader2", password_hash=hasher.hash(password), role="reader"
            )
        )
    from lantern.config import settings

    client.headers["origin"] = settings().origin
    login = client.post("/api/v1/auth/login", json={"username": "reader2", "password": password})
    client.headers["x-csrf-token"] = login.json()["csrf_token"]
    assert client.get(f"/api/v1/sources/{src['id']}/runs").status_code == 403


def test_collections_cross_user_denial(admin, client):
    from lantern.db import engine
    from lantern.db.schema import users

    password = "synthetic-test-password-only-2"
    with engine().begin() as db:
        db.execute(
            users.insert().values(
                username="reader3", password_hash=hasher.hash(password), role="reader"
            )
        )
    col = admin.post("/api/v1/collections", json={"name": "Private"}).json()
    from lantern.config import settings

    client.headers["origin"] = settings().origin
    login = client.post("/api/v1/auth/login", json={"username": "reader3", "password": password})
    client.headers["x-csrf-token"] = login.json()["csrf_token"]
    assert client.get(f"/api/v1/collections/{col['id']}/items").status_code == 404


def test_items_collection_filter(admin):
    src = admin.post(
        "/api/v1/sources", json={"name": "Coll stream", "url": "https://example.org/coll-stream"}
    ).json()
    from lantern.db import engine
    from lantern.db.schema import entries, items, now

    item_id = uuid4()
    with engine().begin() as db:
        db.execute(
            items.insert().values(
                id=item_id,
                canonical_url="https://example.org/coll-only",
                title="Collection stream item",
                text="body",
                content_hash="collhash",
                last_seen_at=now(),
                first_seen_at=now(),
                published_at=now(),
            )
        )
        db.execute(
            entries.insert().values(
                id=uuid4(),
                item_id=item_id,
                source_id=src["id"],
                external_key="coll-stream-article",
                original_url="https://example.org/coll-stream/article",
            )
        )
    admin.post(
        f"/api/v1/items/{item_id}/state",
        json={"saved": True},
    )
    col = admin.post("/api/v1/collections", json={"name": "Stream pick"}).json()
    admin.post(
        f"/api/v1/collections/{col['id']}/items",
        json={"item_id": str(item_id)},
    )
    page = admin.get(f"/api/v1/items?collection={col['id']}").json()
    assert any(row["id"] == str(item_id) for row in page["items"])
    foreign = admin.get(f"/api/v1/items?collection={col['id']}").json()
    assert all(row["id"] == str(item_id) for row in foreign["items"])
    assert admin.get(f"/api/v1/items?collection={uuid4()}").status_code == 404


def test_briefing_refs_normalize_legacy_numeric():
    from lantern.services.briefing_refs import normalize_briefing_body, ref_display_label

    body = {
        "items": [
            {
                "citation": "1",
                "title": "Report",
                "kind": "report",
                "urls": ["https://example.org/a"],
            }
        ],
        "points": [{"text": "Point", "citation_ids": ["1"]}],
    }
    normalize_briefing_body(body)
    assert body["points"][0]["evidence_ids"] == ["ev1"]
    assert body["points"][0]["citation_ids"] == ["1"]
    assert ref_display_label("ev1", body["items"]) == "1"


def test_opml_dedupes_file_and_title_update_preserves_pause(admin):
    from lantern.db import engine
    from lantern.db.schema import sources
    from lantern.domain.opml import render_opml

    url = "https://example.org/opml-pause-" + __import__("uuid").uuid4().hex
    created = admin.post(
        "/api/v1/sources",
        json={"name": "Old title", "url": url},
    ).json()
    paused = admin.patch(
        f"/api/v1/sources/{created['id']}",
        json={"config_version": created["config_version"], "enabled": False},
    ).json()
    due_before = paused["next_due_at"]
    raw_dup = (
        b'<?xml version="1.0"?><opml version="2.0"><body>'
        b'<outline text="Dup" xmlUrl="' + url.encode() + b'"/>'
        b'<outline text="Dup2" xmlUrl="' + url.encode() + b'"/>'
        b"</body></opml>"
    )
    dup_preview = admin.post(
        "/api/v1/imports/sources/opml/preview",
        files={"file": ("dup.opml", raw_dup, "text/xml")},
    )
    assert dup_preview.status_code == 200
    assert dup_preview.json()["duplicates_in_file"]

    raw = render_opml([{"title": "New title", "url": url}]).encode()
    preview = admin.post(
        "/api/v1/imports/sources/opml/preview",
        files={"file": ("t.opml", raw, "text/xml")},
    )
    assert preview.status_code == 200
    body = preview.json()
    assert not body["duplicates_in_file"]
    assert body["title_updates"] and body["title_updates"][0]["proposed_name"] == "New title"
    applied = admin.post(
        "/api/v1/imports/sources/opml",
        data={"update_existing": "true"},
        files={"file": ("t.opml", raw, "text/xml")},
    )
    assert applied.status_code == 200
    assert applied.json()["updated"] == 1
    with engine().connect() as db:
        row = db.execute(sources.select().where(sources.c.url == url)).mappings().one()
    assert row["name"] == "New title"
    assert row["enabled"] is False
    from datetime import datetime

    assert row["next_due_at"] == datetime.fromisoformat(due_before)


def test_since_briefing_new_stories_use_publication_time(admin):
    from datetime import UTC, datetime, timedelta
    from urllib.parse import quote

    from lantern.db import engine
    from lantern.db.schema import entries, items, revisions

    cutoff = datetime(2026, 11, 1, 12, 0, tzinfo=UTC)
    as_of = datetime(2026, 11, 2, 12, 0, tzinfo=UTC)
    src = admin.post(
        "/api/v1/sources",
        json={"name": "Since briefing pub", "url": "https://example.org/since-pub-" + uuid4().hex},
    ).json()
    old_published = cutoff - timedelta(hours=2)
    new_published = cutoff + timedelta(hours=1)
    late_collect = as_of - timedelta(minutes=10)
    early_collect = cutoff - timedelta(days=1)

    id_late_collect_old_pub = uuid4()
    id_new_pub = uuid4()
    id_undated = uuid4()

    with engine().begin() as db:
        for item_id, title, published, first_seen in (
            (id_late_collect_old_pub, "Old publish late collect", old_published, late_collect),
            (id_new_pub, "New publish", new_published, early_collect),
            (id_undated, "Undated", None, late_collect),
        ):
            db.execute(
                items.insert().values(
                    id=item_id,
                    canonical_url=f"https://example.org/since-pub/{item_id}",
                    title=title,
                    text="body",
                    content_hash=f"hash-{item_id}",
                    last_seen_at=late_collect,
                    first_seen_at=first_seen,
                    published_at=published,
                )
            )
            db.execute(
                entries.insert().values(
                    id=uuid4(),
                    item_id=item_id,
                    source_id=src["id"],
                    external_key=str(item_id),
                    original_url=f"https://example.org/since-pub/{item_id}/article",
                )
            )
        observed = cutoff + timedelta(minutes=30)
        for item_id in (id_late_collect_old_pub, id_new_pub, id_undated):
            db.execute(
                revisions.insert().values(
                    item_id=item_id,
                    content_hash=f"rev-{item_id}",
                    title="Revised",
                    text="body",
                    observed_at=observed,
                )
            )

    query = (
        "/api/v1/overview/since-briefing?"
        f"limit=100&cutoff={quote(cutoff.isoformat().replace('+00:00', 'Z'))}"
        f"&as_of={quote(as_of.isoformat().replace('+00:00', 'Z'))}"
    )
    payload = admin.get(query).json()
    ids = {row["item_id"] for row in payload["new_stories"]}
    update_ids = {row["item_id"] for row in payload["updates"]}
    assert str(id_new_pub) in ids
    assert str(id_new_pub) not in update_ids
    assert str(id_late_collect_old_pub) not in ids
    assert str(id_late_collect_old_pub) in update_ids
    assert str(id_undated) not in ids
    assert str(id_undated) not in update_ids


def test_since_briefing_defaults(admin):
    payload = admin.get("/api/v1/overview/since-briefing").json()
    assert payload.get("has_completed_briefing") is False
    assert "label" in payload and "as_of" in payload
    assert "new_stories" in payload
    assert payload["cutoff"].endswith("Z")
    assert payload["as_of"].endswith("Z")


def test_since_briefing_expand_accepts_zulu_and_space_offset(admin):
    from urllib.parse import quote

    first = admin.get("/api/v1/overview/since-briefing?limit=5").json()
    assert (
        admin.get(
            "/api/v1/overview/since-briefing?"
            f"limit=100&cutoff={quote(first['cutoff'])}&as_of={quote(first['as_of'])}"
        ).status_code
        == 200
    )
    broken_as_of = first["as_of"].replace("Z", " 00:00")
    assert (
        admin.get(
            "/api/v1/overview/since-briefing?"
            f"limit=100&cutoff={quote(first['cutoff'])}&as_of={quote(broken_as_of)}"
        ).status_code
        == 200
    )


def test_since_briefing_same_story_does_not_force_partial(admin):
    from tests.feed_fixtures import two_posts

    one, two = two_posts(admin)
    admin.post(
        "/api/v1/relationships",
        json={"left_id": one["id"], "right_id": two["id"], "relationship": "same_event"},
    )
    payload = admin.get("/api/v1/overview/since-briefing?limit=5").json()
    assert payload["partial"] is False
    assert payload["counts"]["new_stories_total"] == 1


def test_since_briefing_kev_respects_frozen_as_of(admin):
    from datetime import UTC, datetime
    from urllib.parse import quote

    from sqlalchemy.dialects.postgresql import insert

    from lantern.db import engine
    from lantern.db.schema import cisa_kev, now

    first = admin.get("/api/v1/overview/since-briefing?limit=5").json()
    cutoff, as_of = first["cutoff"], first["as_of"]
    stamped = now()
    with engine().begin() as db:
        db.execute(
            insert(cisa_kev).values(
                cve_id="CVE-2098-8888",
                date_added=datetime(2098, 6, 1, tzinfo=UTC).date(),
                due_date=None,
                required_action="Patch",
                ransomware_use="unknown",
                vendor_project="Test",
                product="Widget",
                vulnerability_name="Synthetic future KEV",
                short_description="Outside frozen window",
                source_url="https://www.cisa.gov/known-exploited-vulnerabilities-catalog",
                synced_at=stamped,
            )
        )
    frozen = admin.get(
        f"/api/v1/overview/since-briefing?limit=100&cutoff={quote(cutoff)}&as_of={quote(as_of)}"
    ).json()
    assert all(row["cve_id"] != "CVE-2098-8888" for row in frozen["kev_additions"])


def test_since_briefing_expansion_preserves_window(admin):
    from urllib.parse import quote

    from tests.test_reader import ingest

    first = admin.get("/api/v1/overview/since-briefing?limit=5").json()
    cutoff, as_of = first["cutoff"], first["as_of"]
    ingest(admin)
    frozen = admin.get(
        f"/api/v1/overview/since-briefing?limit=100&cutoff={quote(cutoff)}&as_of={quote(as_of)}"
    ).json()
    fresh = admin.get("/api/v1/overview/since-briefing?limit=100").json()
    assert frozen["cutoff"] == cutoff
    assert frozen["as_of"] == as_of
    assert fresh["counts"]["new_stories_total"] >= frozen["counts"]["new_stories_total"]


def test_opml_export_requires_rss_group_when_no_ids(admin):
    assert (
        admin.post("/api/v1/exports/sources/opml", json={"groups": ["telegram"]}).status_code == 404
    )


def test_opml_export_strips_control_characters_in_title(admin):
    from lantern.domain.opml import parse_opml

    name = "Line\nbreak\tname"
    url = "https://example.org/opml-nl-" + __import__("uuid").uuid4().hex
    admin.post("/api/v1/sources", json={"name": name, "url": url})
    exported = admin.post("/api/v1/exports/sources/opml", json={"groups": ["rss"]}).content
    feeds = parse_opml(exported)
    assert feeds[0].title == "Line break name"


def test_opml_unicode_export_reimport(admin):
    from lantern.domain.opml import parse_opml

    name = "فید آزمایشی یونیکد"
    url = "https://example.org/opml-unicode-" + __import__("uuid").uuid4().hex
    admin.post("/api/v1/sources", json={"name": name, "url": url})
    exported = admin.post("/api/v1/exports/sources/opml", json={"groups": ["rss"]}).content
    feeds = parse_opml(exported)
    assert any(feed.url == url and feed.title == name for feed in feeds)
    preview = admin.post(
        "/api/v1/imports/sources/opml/preview",
        files={"file": ("roundtrip.opml", exported, "text/xml")},
    )
    assert preview.status_code == 200
    dup = preview.json()["duplicates"]
    assert dup and dup[0]["existing_name"] == name
