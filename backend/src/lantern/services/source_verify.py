"""Probe source reachability without committing ingest rows."""

from datetime import timedelta

from lantern.db.schema import now
from lantern.domain.content import PolicyError
from lantern.domain.retry_after import UpstreamLimit, parse_retry_after
from lantern.ingestion.fetch import fetch_json
from lantern.ingestion.nvd import fetch_page
from lantern.ingestion.social import fetch_source, parse_source
from lantern.jobs.cve_sync import nvd_timestamp


def probe(adapter_type: str, url: str, etag, last_modified, fetcher) -> tuple[int, dict]:
    if adapter_type == "nvd":
        moment = now()
        payload = fetch_page(
            {
                "pubStartDate": nvd_timestamp(moment - timedelta(days=1)),
                "pubEndDate": nvd_timestamp(moment),
                "resultsPerPage": 1,
                "startIndex": 0,
            },
            fetcher=fetch_json,
        )
        total = int(payload.get("totalResults") or 0)
        return total, {"reachable": True, "sample_count": min(1, total)}
    response = fetch_source(adapter_type, url, etag, last_modified, fetcher=fetcher)
    if response.status == 429:
        raise UpstreamLimit(parse_retry_after(response.headers.get("retry-after")))
    if response.status in {401, 403}:
        raise PolicyError(f"upstream_{response.status}")
    if response.status == 304:
        return 0, {"reachable": True, "not_modified": True}
    if response.status != 200:
        raise PolicyError(f"upstream_{response.status}")
    entries = parse_source(response.body, adapter_type)
    return len(entries), {"reachable": True, "sample_count": len(entries)}
