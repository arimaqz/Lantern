"""Bounded OPML parse for RSS/Atom outline import (no network)."""

from __future__ import annotations

import re
from dataclasses import dataclass
from xml.etree.ElementTree import Element

from defusedxml import ElementTree as DefusedET

from lantern.domain.content import PolicyError

MAX_BYTES = 2 * 1024 * 1024
MAX_OUTLINES = 2000
MAX_DEPTH = 32


@dataclass(frozen=True)
class OpmlFeed:
    title: str
    url: str
    folder_path: tuple[str, ...]


def _local(tag: str) -> str:
    if "}" in tag:
        return tag.rsplit("}", 1)[-1]
    return tag


def _text(el: Element | None) -> str:
    if el is None or el.text is None:
        return ""
    return el.text.strip()


def parse_opml(raw: bytes) -> list[OpmlFeed]:
    if len(raw) > MAX_BYTES:
        raise PolicyError("opml_too_large")
    head = raw.lstrip()[:256].lower()
    if head.startswith(b"<!doctype"):
        raise PolicyError("opml_dtd_forbidden")
    try:
        root = DefusedET.fromstring(raw)
    except Exception as exc:
        raise PolicyError("invalid_opml_xml") from exc
    if _local(root.tag) != "opml":
        raise PolicyError("invalid_opml_root")
    body = next((c for c in root if _local(c.tag) == "body"), None)
    if body is None:
        return []

    feeds: list[OpmlFeed] = []

    def walk(node: Element, folders: tuple[str, ...], depth: int) -> None:
        if depth > MAX_DEPTH:
            raise PolicyError("opml_nesting_limit")
        if len(feeds) >= MAX_OUTLINES:
            raise PolicyError("opml_outline_limit")
        if _local(node.tag) != "outline":
            return
        title = node.attrib.get("title") or node.attrib.get("text") or ""
        url = node.attrib.get("xmlUrl") or node.attrib.get("xmlurl") or ""
        title = " ".join(title.split())[:500]
        if url:
            feeds.append(OpmlFeed(title=title or url, url=url.strip(), folder_path=folders))
        name = node.attrib.get("text") or title
        child_folder = folders + (name[:120],) if name else folders
        for child in node:
            walk(child, child_folder, depth + 1)

    for child in body:
        walk(child, (), 1)
    return feeds


def _xml_attr(value: str) -> str:
    cleaned = re.sub(r"[\x00-\x1f\x7f]", " ", value or "")
    cleaned = " ".join(cleaned.split())
    return cleaned.replace("&", "&amp;").replace('"', "&quot;").replace("<", "&lt;")


def render_opml(feeds: list[dict]) -> str:
    """feeds: {title, url}"""
    lines = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<opml version="2.0">',
        "<head><title>Lantern subscriptions</title></head>",
        "<body>",
    ]
    for feed in feeds:
        title = _xml_attr(feed.get("title") or feed.get("name") or "")
        url = _xml_attr(feed["url"])
        lines.append(f'  <outline type="rss" text="{title}" title="{title}" xmlUrl="{url}"/>')
    lines.extend(["</body>", "</opml>"])
    return "\n".join(lines) + "\n"
