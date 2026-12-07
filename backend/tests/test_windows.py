from datetime import UTC, datetime
from zoneinfo import ZoneInfo

from lantern.domain.windows import bounds


def test_bounds_24h_starts_at_yesterday_midnight_utc():
    reference = datetime(2026, 3, 15, 14, 30, tzinfo=UTC)
    start, end = bounds("24h", "UTC", reference, window_timezone="UTC")
    assert end == reference
    assert start == datetime(2026, 3, 14, 0, 0, tzinfo=UTC)


def test_bounds_7d_starts_six_local_midnights_ago():
    reference = datetime(2026, 3, 15, 14, 30, tzinfo=UTC)
    start, end = bounds("7d", "UTC", reference, window_timezone="UTC")
    assert end == reference
    assert start == datetime(2026, 3, 9, 0, 0, tzinfo=UTC)


def test_bounds_24h_respects_window_timezone():
    reference = datetime(2026, 6, 15, 20, 0, tzinfo=UTC)
    start, end = bounds("24h", "Asia/Tehran", reference, window_timezone="Asia/Tehran")
    assert end == reference
    tehran = ZoneInfo("Asia/Tehran")
    expected = datetime(2026, 6, 14, 0, 0, tzinfo=tehran).astimezone(UTC)
    assert start == expected


def test_bounds_today_still_uses_profile_timezone_not_window_timezone():
    reference = datetime(2026, 6, 15, 20, 0, tzinfo=UTC)
    start, _ = bounds("today", "Asia/Tehran", reference, window_timezone="UTC")
    tehran = ZoneInfo("Asia/Tehran")
    expected = datetime(2026, 6, 15, 0, 0, tzinfo=tehran).astimezone(UTC)
    assert start == expected
