from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from xml.etree.ElementTree import ParseError

from defusedxml import ElementTree as ET
from defusedxml.common import DefusedXmlException

from lantern.domain.content import Entry, PolicyError, clean_text, public_url
from lantern.ingestion.fetch import MAX_BYTES

MAX_ENTRIES = 500


def entry_key(guid: str, url: str) -> str:
    """Stable upstream entry id: prefer permalink when guid is wrong or reused."""
    guid = guid.strip()
    if not guid:
        return url
    if guid == url:
        return guid
    # Guid is a shortened form of the same article URL — use the full permalink.
    if url.startswith(guid) or url.rstrip("/") == guid.rstrip("/"):
        return url
    if guid.startswith("http") and url.startswith("http") and guid != url:
        return url
    return guid


def date(value: str) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        try:
            parsed = parsedate_to_datetime(value)
        except (ValueError, TypeError, OverflowError):
            return None
    return parsed.replace(tzinfo=UTC) if parsed.tzinfo is None else parsed.astimezone(UTC)


def parse(body: bytes) -> list[Entry]:
    if len(body) > MAX_BYTES:
        raise PolicyError("response_too_large")
    try:
        root = ET.fromstring(body, forbid_dtd=True, forbid_entities=True, forbid_external=True)
    except (ParseError, DefusedXmlException):
        raise PolicyError("invalid_xml") from None
    stack = [(root, 0)]
    while stack:
        node, depth = stack.pop()
        if depth > 32:
            raise PolicyError("xml_too_deep")
        stack.extend((child, depth + 1) for child in node)

    def tag(element):
        return element.tag.rsplit("}", 1)[-1]

    if tag(root) not in {"rss", "feed", "RDF"}:
        raise PolicyError("not_a_feed")
    nodes = [e for e in root.iter() if tag(e) in {"item", "entry"}]
    # Publisher feeds list newest items first.
    if len(nodes) > MAX_ENTRIES:
        nodes = nodes[:MAX_ENTRIES]
    if not nodes:
        return []
    result: list[Entry] = []
    for node in nodes:

        def text(*names: str, current=node) -> str:
            return next(("".join(e.itertext()) for e in current if tag(e) in names), "")

        link = next(
            (
                e.attrib.get("href", "") or (e.text or "")
                for e in node
                if tag(e) == "link" and e.attrib.get("rel", "alternate") == "alternate"
            ),
            "",
        )
        if not link:
            continue
        try:
            url = public_url(link.strip())
        except PolicyError:
            continue
        key = entry_key(text("guid", "id"), url)
        if len(key) > 2048:
            continue
        result.append(
            Entry(
                key,
                url,
                clean_text(text("title"), 500) or "Untitled",
                clean_text(text("encoded", "content", "description", "summary")),
                date(text("pubDate") or text("published") or text("date")),
            )
        )
    if not result:
        raise PolicyError("missing_original_url")
    return result
