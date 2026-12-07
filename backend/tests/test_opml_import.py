import uuid

from lantern.domain.opml import render_opml
from lantern.domain.youtube import feed_url
from tests.test_youtube import CHANNEL_ID, CHANNEL_PAGE


def test_opml_creates_new_feed_with_identity(admin):
    url = "https://example.org/opml-new-" + uuid.uuid4().hex
    raw = render_opml([{"title": "Fresh OPML", "url": url}]).encode()
    assert admin.post(
        "/api/v1/imports/sources/opml/preview",
        files={"file": ("new.opml", raw, "text/xml")},
    ).json()["new"]
    stats = admin.post(
        "/api/v1/imports/sources/opml",
        files={"file": ("new.opml", raw, "text/xml")},
    ).json()
    assert stats["created"] == 1
    assert admin.get("/api/v1/sources").json()[-1]["url"] == url


def test_opml_youtube_atom_matches_existing_channel(admin):
    admin.post(
        "/api/v1/sources",
        json={"name": "YouTube primary", "adapter_type": "youtube", "url": CHANNEL_PAGE},
    )
    raw = render_opml([{"title": "Atom dup", "url": feed_url(CHANNEL_ID)}]).encode()
    preview = admin.post(
        "/api/v1/imports/sources/opml/preview",
        files={"file": ("yt.opml", raw, "text/xml")},
    ).json()
    assert preview["new"] == []
    assert preview["duplicates"]
    stats = admin.post(
        "/api/v1/imports/sources/opml",
        files={"file": ("yt.opml", raw, "text/xml")},
    ).json()
    assert stats["created"] == 0 and stats["skipped"] == 1


def test_opml_duplicate_aliases_in_file(admin):
    url = "https://example.org/opml-alias-" + uuid.uuid4().hex
    raw = (
        b'<?xml version="1.0"?><opml version="2.0"><body>'
        b'<outline text="A" xmlUrl="' + url.encode() + b'"/>'
        b'<outline text="B" xmlUrl="' + url.encode() + b'"/>'
        b"</body></opml>"
    )
    preview = admin.post(
        "/api/v1/imports/sources/opml/preview",
        files={"file": ("dup.opml", raw, "text/xml")},
    ).json()
    assert preview["duplicates_in_file"]
    stats = admin.post(
        "/api/v1/imports/sources/opml",
        files={"file": ("dup.opml", raw, "text/xml")},
    ).json()
    assert stats["created"] == 1


def test_opml_preview_counts_match_apply(admin):
    url = "https://example.org/opml-apply-" + uuid.uuid4().hex
    raw = render_opml([{"title": "Tracked", "url": url}]).encode()
    preview = admin.post(
        "/api/v1/imports/sources/opml/preview",
        files={"file": ("track.opml", raw, "text/xml")},
    ).json()
    stats = admin.post(
        "/api/v1/imports/sources/opml",
        files={"file": ("track.opml", raw, "text/xml")},
    ).json()
    assert stats["created"] == len(preview["new"])
    retry = admin.post(
        "/api/v1/imports/sources/opml",
        files={"file": ("track.opml", raw, "text/xml")},
    ).json()
    assert retry["created"] == 0 and retry["skipped"] == 1
