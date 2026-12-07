from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from lantern.domain.content import PolicyError


def kev_date_bounds(
    period: str, timezone: str, reference: datetime
) -> tuple[date | None, date | None]:
    """Inclusive calendar-date window for CISA dateAdded in the viewer timezone."""
    try:
        zone = ZoneInfo(timezone)
    except (ZoneInfoNotFoundError, ValueError):
        raise PolicyError("invalid_timezone") from None
    if period == "all":
        return None, None
    today = reference.astimezone(zone).date()
    if period == "today":
        return today, today
    if period == "24h":
        return today - timedelta(days=1), today
    if period == "7d":
        return today - timedelta(days=6), today
    if period == "30d":
        return today - timedelta(days=29), today
    raise PolicyError("invalid_time_range")


def bounds(
    period: str,
    timezone: str,
    reference: datetime,
    *,
    window_timezone: str | None = None,
) -> tuple[datetime | None, datetime]:
    if period == "all":
        return None, reference
    if period == "today":
        try:
            zone = ZoneInfo(timezone)
        except (ZoneInfoNotFoundError, ValueError):
            raise PolicyError("invalid_timezone") from None
        return reference.astimezone(zone).replace(
            hour=0, minute=0, second=0, microsecond=0
        ).astimezone(UTC), reference
    if period not in {"24h", "7d", "30d"}:
        raise PolicyError("invalid_time_range")
    window_tz = window_timezone or "UTC"
    try:
        zone = ZoneInfo(window_tz)
    except (ZoneInfoNotFoundError, ValueError):
        raise PolicyError("invalid_timezone") from None
    today = reference.astimezone(zone).date()
    if period == "24h":
        start_date = today - timedelta(days=1)
    elif period == "7d":
        start_date = today - timedelta(days=6)
    else:
        start_date = today - timedelta(days=29)
    start = datetime.combine(start_date, time.min, tzinfo=zone).astimezone(UTC)
    return start, reference
