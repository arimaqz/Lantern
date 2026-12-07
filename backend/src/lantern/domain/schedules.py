from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from lantern.domain.content import PolicyError


def next_slot(after: datetime, timezone: str, hour: int, minute: int, frequency: str) -> datetime:
    try:
        zone = ZoneInfo(timezone)
    except ZoneInfoNotFoundError:
        raise PolicyError("invalid_timezone") from None
    if (
        after.tzinfo is None
        or not 0 <= hour <= 23
        or not 0 <= minute <= 59
        or frequency not in {"daily", "weekly"}
    ):
        raise PolicyError("invalid_schedule")
    local = after.astimezone(zone)
    for offset in range(9):
        day = local.date() + timedelta(days=offset)
        if frequency == "weekly" and day.weekday() != 0:
            continue
        candidate = datetime(day.year, day.month, day.day, hour, minute)
        # For a skipped wall time, use the next valid minute. For an overlap, fold=0.
        for shift in range(181):
            wall = candidate + timedelta(minutes=shift)
            aware = wall.replace(tzinfo=zone, fold=0)
            utc = aware.astimezone(UTC)
            if utc.astimezone(zone).replace(tzinfo=None) == wall:
                if utc > after:
                    return utc
                break
    raise PolicyError("schedule_unresolvable")


def digest_window_start(local_end: datetime, frequency: str) -> datetime:
    """Calendar-based window start at the same local clock time as the scheduled end."""
    if frequency not in {"daily", "weekly"}:
        raise PolicyError("invalid_schedule")
    if local_end.tzinfo is None:
        raise PolicyError("invalid_schedule")
    days = 7 if frequency == "weekly" else 1
    start_date: date = local_end.date() - timedelta(days=days)
    zone = local_end.tzinfo
    for shift in range(181):
        wall = datetime(
            start_date.year,
            start_date.month,
            start_date.day,
            local_end.hour,
            local_end.minute,
            local_end.second,
            local_end.microsecond,
        ) + timedelta(minutes=shift)
        aware = wall.replace(tzinfo=zone, fold=local_end.fold)
        if aware.astimezone(UTC).astimezone(zone).replace(tzinfo=None) == wall:
            return aware.astimezone(UTC)
    raise PolicyError("schedule_unresolvable")
