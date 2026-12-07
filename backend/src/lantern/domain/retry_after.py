"""Parse bounded Retry-After delays for rate-limited upstream responses."""

from __future__ import annotations

from datetime import UTC, datetime
from email.utils import parsedate_to_datetime

from lantern.domain.content import PolicyError

MAX_RETRY_AFTER_SECONDS = 86400


class UpstreamLimit(PolicyError):
    """Upstream asked us to wait. retry_after is a bounded delay in seconds."""

    def __init__(self, retry_after: int = 0):
        super().__init__("upstream_429")
        self.retry_after = max(0, min(MAX_RETRY_AFTER_SECONDS, int(retry_after)))


def parse_retry_after(
    value: str | None,
    *,
    moment: datetime | None = None,
    floor: int = 0,
) -> int:
    """Return a bounded delay from a delta-seconds or HTTP-date Retry-After value.

    Unparseable values yield 0 so callers can apply their own backoff via ``floor``
    at the call site (for example ``max(parsed, exponential_backoff)``).
    """
    floor = max(0, min(MAX_RETRY_AFTER_SECONDS, int(floor)))
    if value is None:
        return 0
    text = str(value).strip()
    if not text:
        return 0
    parsed_seconds: int | None = None
    if text.isdigit():
        parsed_seconds = int(text)
    else:
        try:
            parsed = parsedate_to_datetime(text)
        except (TypeError, ValueError, OverflowError):
            return 0
        if parsed is None:
            return 0
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=UTC)
        current = moment or datetime.now(UTC)
        parsed_seconds = int((parsed.astimezone(UTC) - current.astimezone(UTC)).total_seconds())
    bounded = min(MAX_RETRY_AFTER_SECONDS, max(0, parsed_seconds))
    return max(floor, bounded) if parsed_seconds is not None else 0
