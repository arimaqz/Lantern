from datetime import UTC, datetime, timedelta

import pytest
from test_lantern import actor, configure
from test_reader import FEED, ingest, source

from lantern.db import engine
from lantern.db.schema import entries, items, revisions
from lantern.domain.windows import bounds
from lantern.ingestion.fetch import Response
from lantern.ingestion.rss import parse
from lantern.jobs.worker import run_once
from lantern.services import daily, private_telegram, reader, stream
from lantern.services.accounts import profile_window_timezone

REFERENCE = datetime(2026, 10, 30, 3, tzinfo=UTC)
START = datetime(2026, 10, 29, 20, 30, tzinfo=UTC)


def seed(admin, dates):
    src = source(admin)
    identities = []
    with engine().begin() as db:
        for index, published in enumerate(dates):
            identity = db.scalar(
                items.insert()
                .values(
                    canonical_url=f"https://example.org/time/{index}",
                    title=f"Synthetic publication {index}",
                    text="Synthetic report only.",
                    content_hash=f"time-{index}",
                    published_at=published,
                    # Collection order deliberately disagrees with publication order.
                    first_seen_at=REFERENCE - timedelta(days=index),
                    last_seen_at=REFERENCE,
                )
                .returning(items.c.id)
            )
            identities.append(identity)
            db.execute(
                entries.insert().values(
                    source_id=src["id"],
                    item_id=identity,
                    external_key=str(index),
                    original_url=f"https://example.org/time/{index}",
                )
            )
            db.execute(
                revisions.insert().values(
                    item_id=identity,
                    content_hash=f"time-{index}",
                    title=f"Synthetic publication {index}",
                    text="Synthetic report only.",
                    observed_at=REFERENCE,
                )
            )
    return identities


@pytest.mark.parametrize("period,delta", [("today", None), ("24h", 1), ("7d", 7)])
def test_publication_windows_and_counts_ignore_collection(admin, monkeypatch, period, delta):
    monkeypatch.setattr(reader, "now", lambda: REFERENCE)
    start = START if delta is None else REFERENCE - timedelta(days=delta)
    dates = [
        start - timedelta(seconds=1),
        start,
        REFERENCE - timedelta(seconds=1),
        REFERENCE,
        REFERENCE + timedelta(days=1),
        None,
    ]
    identities = seed(admin, dates)
    owner = actor()
    if period in {"24h", "7d", "30d"}:
        win_start, win_end = bounds(
            period, "Asia/Tehran", REFERENCE, window_timezone=profile_window_timezone(owner)
        )
    else:
        win_start, win_end = bounds(period, "Asia/Tehran", REFERENCE)
    expected = sorted(
        (
            (dates[index], identities[index])
            for index, published in enumerate(dates)
            if published is not None and win_start <= published < win_end
        ),
        key=lambda row: (row[0], row[1]),
        reverse=True,
    )
    expected_ids = [str(row[1]) for row in expected]
    page = admin.get("/api/v1/items", params={"period": period, "timezone": "Asia/Tehran"})
    assert page.status_code == 200
    assert [row["id"] for row in page.json()["items"]] == expected_ids
    assert reader.dashboard(owner, "Asia/Tehran", period)["new_today"] == len(expected_ids)


def test_publication_cursor_handles_ties_and_multiple_undated_reports(admin):
    identities = seed(admin, [START, REFERENCE, START, None, None])
    expected = sorted(
        identities[:3],
        key=lambda key: ([START, REFERENCE, START][identities.index(key)], key),
        reverse=True,
    )
    expected += sorted(identities[3:], reverse=True)
    cursor = None
    actual = []
    for _ in range(6):
        page = reader.list_items(actor(), limit=1, cursor=cursor)
        actual += [row["id"] for row in page["items"]]
        cursor = page["next_cursor"]
        if cursor is None:
            break
    assert actual == expected
    assert len(actual) == len(set(actual)) == 5


@pytest.mark.parametrize("mode", ["titles", "auto"])
def test_daily_and_source_digest_use_publication_membership(admin, monkeypatch, mode):
    monkeypatch.setattr(daily, "now", lambda: REFERENCE)
    monkeypatch.setattr(daily, "selection", lambda: {"provider": "lmstudio", "model": "fixture"})
    monkeypatch.setattr(
        daily,
        "request_json",
        lambda *args, **_k: {
            "points": [{"text": "Synthetic published report.", "citation_ids": ["1"]}]
        },
    )
    identities = seed(admin, [START - timedelta(seconds=1), START, REFERENCE, None])
    daily.enqueue(actor(), "Asia/Tehran", mode)
    assert run_once("daily_summary")
    report = reader.briefing_list(actor())[0]
    assert [member["item_id"] for member in report["body"]["items"]] == [str(identities[1])]
    assert report["body"]["time_basis"] == "publication"
    digest = reader.create_briefing(actor(), START, REFERENCE)
    assert [member["item_id"] for member in digest["body"]["items"]] == [str(identities[1])]


def test_private_publication_window_counts_and_cursor_preserve_owner_scope(admin, monkeypatch):
    for module in (reader, stream, private_telegram):
        monkeypatch.setattr(module, "now", lambda: REFERENCE)
    owner = actor()
    configure(owner)
    private_telegram.commit_batch(
        owner,
        123,
        "Synthetic channel",
        [
            {
                "id": index,
                "text": f"Synthetic private {index}",
                "published_at": published,
                "original_url": f"https://t.me/c/123/{index}",
            }
            for index, published in enumerate(
                [START - timedelta(seconds=1), START, None, REFERENCE], 1
            )
        ],
        4,
    )
    page = stream.list_items(owner, period="today", timezone="Asia/Tehran")
    assert len(page["items"]) == 1 and page["items"][0]["published_at"] == START
    assert stream.dashboard(owner, "Asia/Tehran")["new_today"] == 1
    assert (
        len(private_telegram.list_posts(owner, period="today", timezone="Asia/Tehran")["items"])
        == 1
    )
    cursor = None
    actual = []
    for _ in range(5):
        page = private_telegram.list_posts(owner, limit=1, cursor=cursor)
        actual += [row["id"] for row in page["items"]]
        cursor = page["next_cursor"]
        if cursor is None:
            break
    assert len(actual) == len(set(actual)) == 4


def test_atom_published_wins_over_updated_and_updated_only_is_undated():
    entry = (
        '<feed xmlns="http://www.w3.org/2005/Atom"><entry><id>1</id>'
        '<title>Synthetic</title><link href="https://example.org/atom"/>'
        "<updated>2026-10-30T03:00:00Z</updated>{published}</entry></feed>"
    )
    assert (
        parse(entry.format(published="<published>2026-10-29T20:30:00Z</published>").encode())[
            0
        ].published
        == START
    )
    assert parse(entry.format(published="").encode())[0].published is None


def test_ingestion_fills_missing_publication_without_replacing_known_original(admin):
    src, item = ingest(admin)
    with engine().begin() as db:
        db.execute(items.update().values(published_at=None))
    admin.post(f"/api/v1/sources/{src['id']}/refresh")
    assert run_once(fetcher=lambda *_: Response(200, FEED, {}))
    detail = reader.item_detail(item["id"], actor())
    original = detail["published_at"]
    assert original is not None
    body = FEED.replace(b"<pubDate>", b"<ignored>").replace(b"</pubDate>", b"</ignored>")
    body = body.replace(b"</guid>", b"</guid><pubDate>2020-01-01T00:00:00Z</pubDate>")
    admin.post(f"/api/v1/sources/{src['id']}/refresh")
    assert run_once(fetcher=lambda *_: Response(200, body, {}))
    assert reader.item_detail(item["id"], actor())["published_at"] == original
