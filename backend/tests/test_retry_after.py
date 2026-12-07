from datetime import UTC, datetime

from lantern.domain.retry_after import (
    MAX_RETRY_AFTER_SECONDS,
    UpstreamLimit,
    parse_retry_after,
)


def test_parse_retry_after_delta_seconds():
    assert parse_retry_after("120") == 120
    assert parse_retry_after("999999") == MAX_RETRY_AFTER_SECONDS


def test_parse_retry_after_http_date():
    moment = datetime(2026, 3, 14, 12, 0, 0, tzinfo=UTC)
    header = "Sat, 14 Mar 2026 12:05:00 GMT"
    assert parse_retry_after(header, moment=moment) == 300


def test_parse_retry_after_floor():
    assert parse_retry_after(None, floor=60) == 0
    assert parse_retry_after("10", floor=60) == 60


def test_upstream_limit_bounds_retry():
    exc = UpstreamLimit(parse_retry_after("7200"))
    assert exc.retry_after == 7200
    assert str(exc) == "upstream_429"
