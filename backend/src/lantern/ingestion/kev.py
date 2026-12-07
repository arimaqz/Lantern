"""CISA KEV catalog fetch; returns HTTP response only, no database writes."""

from __future__ import annotations

from lantern.domain.content import PolicyError, public_url
from lantern.domain.retry_after import UpstreamLimit, parse_retry_after
from lantern.ingestion.fetch import JSON_CONTENT_TYPES, Response, fetch

# CISA serves JSON with vendor-specific Content-Type values.
KEV_CONTENT_TYPES = JSON_CONTENT_TYPES + ("octet-stream", "text/plain", "javascript")

KEV_FEED_URL = "https://www.cisa.gov/sites/default/files/feeds/known_exploited_vulnerabilities.json"
MAX_JSON_BYTES = 8 * 1024 * 1024


def fetch_catalog(
    *,
    etag: str | None = None,
    modified: str | None = None,
    fetcher=fetch,
) -> Response:
    url = public_url(KEV_FEED_URL)
    response = fetcher(
        url,
        etag=etag,
        modified=modified,
        allowed_content=KEV_CONTENT_TYPES,
        extra_headers={"Accept": "application/json"},
    )
    if response.status == 304:
        return response
    if response.status == 429:
        raise UpstreamLimit(parse_retry_after(response.headers.get("retry-after")))
    if response.status != 200:
        raise PolicyError(f"upstream_{response.status}")
    if len(response.body) > MAX_JSON_BYTES:
        raise PolicyError("upstream_body_too_large")
    return response
