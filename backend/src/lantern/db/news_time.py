"""Publication ordering; an internal cursor floor keeps undated reports last."""

from datetime import UTC, datetime

import sqlalchemy as sa

UNDATED = datetime.min.replace(tzinfo=UTC)


def publication_order(column):
    # The sentinel is only for ordering/cursors, never a report's publication date.
    return sa.func.coalesce(column, UNDATED)


def publication_cursor(row: dict) -> str:
    return f"{(row['published_at'] or UNDATED).isoformat()}|{row['id']}"
