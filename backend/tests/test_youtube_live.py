"""Live YouTube Atom feed checks (opt-in)."""

from __future__ import annotations

import os

import pytest
from youtube_channels import YOUTUBE_LIVE_CHANNELS

from lantern.domain.social import normalize_source
from lantern.ingestion.fetch import fetch
from lantern.ingestion.youtube import feed_title, parse

pytestmark = pytest.mark.live

live_enabled = os.environ.get("LANTERN_LIVE_TESTS") == "1"


@pytest.fixture(scope="session", autouse=True)
def database():
    """Live YouTube checks do not need PostgreSQL."""
    yield


@pytest.fixture(autouse=True)
def clean(database):
    yield


skip_live = pytest.mark.skipif(
    not live_enabled,
    reason="Set LANTERN_LIVE_TESTS=1 to run live YouTube channel checks",
)


@pytest.mark.parametrize("channel", YOUTUBE_LIVE_CHANNELS, ids=lambda c: c.name)
@skip_live
def test_normalize_live_channel_url(channel):
    assert normalize_source("youtube", channel.page_url) == channel.feed_url
    assert normalize_source("rss", channel.feed_url) == channel.feed_url


@pytest.mark.parametrize("channel", YOUTUBE_LIVE_CHANNELS, ids=lambda c: c.name)
@skip_live
def test_fetch_and_parse_live_feed(channel):
    os.environ.pop("LANTERN_TEST_MODE", None)
    response = fetch(channel.feed_url)
    assert response.status == 200
    assert response.body
    title = feed_title(response.body)
    assert title and title.strip()
    entries = parse(response.body)
    assert entries, f"{channel.name} feed had no entries"
    first = entries[0]
    assert first.title.strip()
    assert first.url.startswith("https://www.youtube.com/watch?v=")
    assert len(first.key) == 11
