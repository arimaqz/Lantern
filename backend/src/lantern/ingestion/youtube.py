"""Parse YouTube channel Atom feeds (videos.xml)."""

from __future__ import annotations

from xml.etree.ElementTree import ParseError

from defusedxml import ElementTree as ET
from defusedxml.common import DefusedXmlException

from lantern.domain.content import Entry, PolicyError, clean_text
from lantern.domain.youtube import watch_url
from lantern.ingestion.fetch import MAX_BYTES
from lantern.ingestion.rss import date

MAX_ENTRIES = 500
YT_NS = "{http://www.youtube.com/xml/schemas/2015}"
MEDIA_NS = "{http://search.yahoo.com/mrss/}"


def _tag(element) -> str:
    return element.tag.rsplit("}", 1)[-1]


def _text(node, *names: str) -> str:
    return next(("".join(e.itertext()) for e in node if _tag(e) in names), "")


def _video_id(node) -> str:
    direct = _text(node, "videoId")
    if direct:
        return direct.strip()
    for child in node:
        if child.tag == f"{YT_NS}videoId" and child.text:
            return child.text.strip()
    entry_id = _text(node, "id")
    if entry_id.startswith("yt:video:"):
        return entry_id.removeprefix("yt:video:").strip()
    return ""


def _description(node) -> str:
    for child in node:
        if child.tag == f"{MEDIA_NS}group":
            for part in child:
                if part.tag == f"{MEDIA_NS}description" and part.text:
                    return clean_text(part.text)
    return clean_text(_text(node, "summary", "content", "description"))


def feed_title(body: bytes) -> str | None:
    if len(body) > MAX_BYTES:
        return None
    try:
        root = ET.fromstring(body, forbid_dtd=True, forbid_entities=True, forbid_external=True)
    except (ParseError, DefusedXmlException):
        return None
    if _tag(root) != "feed":
        return None
    title = clean_text(_text(root, "title"), 200)
    return title or None


def parse(body: bytes) -> list[Entry]:
    if len(body) > MAX_BYTES:
        raise PolicyError("response_too_large")
    try:
        root = ET.fromstring(body, forbid_dtd=True, forbid_entities=True, forbid_external=True)
    except (ParseError, DefusedXmlException):
        raise PolicyError("invalid_xml") from None
    if _tag(root) != "feed":
        raise PolicyError("not_a_feed")
    nodes = [e for e in root.iter() if _tag(e) == "entry"]
    if len(nodes) > MAX_ENTRIES:
        nodes = nodes[:MAX_ENTRIES]
    if not nodes:
        return []
    result: list[Entry] = []
    for node in nodes:
        video_id = _video_id(node)
        if not video_id:
            continue
        url = watch_url(video_id)
        title = clean_text(_text(node, "title"), 500) or "Untitled video"
        published = date(_text(node, "published") or _text(node, "updated"))
        text = _description(node)
        result.append(Entry(video_id, url, title, text, published))
    if not result:
        raise PolicyError("empty_youtube_feed")
    return result
