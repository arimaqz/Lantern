import ipaddress
import re
import time
from pathlib import Path
from urllib.parse import urlsplit

import httpx

from lantern.domain.content import Entry, PolicyError
from lantern.domain.social import rsshub_route
from lantern.domain.source_errors import social_http_error
from lantern.ingestion.fetch import MAX_BYTES, Response, fetch
from lantern.ingestion.rss import parse
from lantern.ingestion.youtube import parse as parse_youtube
from lantern.runtime_social import resolve_rsshub_key_file, resolve_rsshub_url


def fetch_source(kind: str, url: str, etag=None, modified=None, fetcher=fetch) -> Response:
    if kind in {"rss", "youtube"}:
        return fetcher(url, etag, modified) if etag or modified else fetcher(url)
    base = resolve_rsshub_url()
    p = urlsplit(base)
    try:
        allowed = ipaddress.ip_address(p.hostname or "").is_loopback
    except ValueError:
        allowed = p.hostname in {"localhost", "host.docker.internal", "social-gateway"}
    if (
        not allowed
        or p.scheme not in {"http", "https"}
        or p.username
        or p.password
        or p.path
        or p.query
        or p.fragment
    ):
        raise PolicyError("invalid_rsshub_endpoint")
    key_path = resolve_rsshub_key_file()
    if not key_path:
        raise PolicyError("rsshub_setup_required")
    try:
        key = Path(key_path).read_text().strip()
    except OSError:
        raise PolicyError("rsshub_setup_required") from None
    if not key or len(key) > 4096 or any(c.isspace() for c in key):
        raise PolicyError("rsshub_setup_required")
    headers = {"Authorization": "Bearer " + key, "Accept-Encoding": "identity"}
    if etag:
        headers["If-None-Match"] = etag
    if modified:
        headers["If-Modified-Since"] = modified
    deadline = time.monotonic() + 35
    route = base + rsshub_route(kind, url)
    try:
        with httpx.Client(
            timeout=httpx.Timeout(35, connect=3), trust_env=False, follow_redirects=False
        ) as client:
            with client.stream("GET", route, headers=headers) as response:
                raw = bytearray()
                for chunk in response.iter_bytes():
                    if time.monotonic() > deadline:
                        raise PolicyError("rsshub_timeout")
                    raw.extend(chunk)
                    if len(raw) > MAX_BYTES:
                        raise PolicyError("response_too_large")
                if response.status_code in {301, 302, 303, 307, 308}:
                    raise PolicyError("rsshub_redirect_forbidden")
                if response.status_code not in {200, 304, 429}:
                    raise social_http_error(response.status_code, bytes(raw))
                if response.status_code == 200 and not any(
                    t in response.headers.get("content-type", "") for t in ("xml", "rss", "atom")
                ):
                    raise PolicyError("unexpected_content_type")
                return Response(response.status_code, bytes(raw), dict(response.headers))
    except PolicyError:
        raise
    except httpx.ConnectError:
        raise PolicyError("rsshub_unreachable") from None
    except httpx.TimeoutException:
        raise PolicyError("rsshub_timeout") from None
    except httpx.HTTPError:
        raise PolicyError("rsshub_http_error") from None


def parse_source(body: bytes, kind: str = "rss") -> list[Entry]:
    if kind == "youtube":
        return parse_youtube(body)
    from lantern.domain.youtube import video_id_from_url, watch_url

    result = parse(body)
    normalized: list[Entry] = []
    for item in result:
        video_id = video_id_from_url(item.url)
        if video_id:
            normalized.append(
                Entry(video_id, watch_url(video_id), item.title, item.text, item.published)
            )
        else:
            normalized.append(item)
    result = normalized
    for item in result:
        p = urlsplit(item.url)
        if kind == "telegram" and (
            p.hostname not in {"t.me", "telegram.me"}
            or not re.fullmatch(r"/[A-Za-z0-9_]+/[0-9]+", p.path)
        ):
            raise PolicyError("social_original_url_required")
        if kind == "x" and (
            p.hostname not in {"x.com", "twitter.com", "www.x.com", "www.twitter.com"}
            or not re.fullmatch(r"/[A-Za-z0-9_]+/status/[0-9]+", p.path)
        ):
            raise PolicyError("social_original_url_required")
    return result
