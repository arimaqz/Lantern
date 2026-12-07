"""NVD CVE API 2.0 fetch adapter; returns JSON only, no database writes."""

from __future__ import annotations

import json
from urllib.parse import urlencode, urlsplit

from lantern.domain.content import PolicyError, public_url
from lantern.domain.cve import NVD_CVE_API
from lantern.domain.retry_after import UpstreamLimit, parse_retry_after
from lantern.ingestion.fetch import Response, fetch_json

MAX_JSON_BYTES = 5 * 1024 * 1024


def _build_url(params: dict[str, str | int]) -> str:
    cleaned = {k: str(v) for k, v in params.items() if v is not None and str(v) != ""}
    query = urlencode(cleaned)
    base = public_url(NVD_CVE_API)
    split = urlsplit(base)
    path = split.path or "/"
    url = f"{split.scheme}://{split.netloc}{path}"
    if query:
        url = f"{url}?{query}"
    return public_url(url)


def fetch_page(params: dict[str, str | int], *, fetcher=fetch_json) -> dict:
    url = _build_url(params)
    response: Response = fetcher(url)
    if response.status == 429:
        raise UpstreamLimit(parse_retry_after(response.headers.get("retry-after")))
    if response.status != 200:
        raise PolicyError(f"upstream_{response.status}")
    if len(response.body) > MAX_JSON_BYTES:
        raise PolicyError("upstream_body_too_large")
    try:
        payload = json.loads(response.body)
    except json.JSONDecodeError as exc:
        raise PolicyError("invalid_json") from exc
    if not isinstance(payload, dict):
        raise PolicyError("invalid_json")
    return payload
