import sqlalchemy as sa

from lantern.db import engine
from lantern.db.schema import sources
from lantern.services.default_sources import ensure_default_sources


def test_fresh_catalog_installs_no_youtube(database):
    with engine().begin() as db:
        created = ensure_default_sources(db)
        assert created > 0
        youtube = db.scalar(
            sa.select(sa.func.count())
            .select_from(sources)
            .where(sources.c.adapter_type == "youtube", sources.c.archived.is_(False))
        )
        assert youtube == 0


def test_source_suggestions_list_youtube_until_added(admin):
    suggested = admin.get("/api/v1/sources/suggestions").json()
    assert {row["name"] for row in suggested} >= {
        "LiveOverflow",
        "John Hammond",
        "IppSec",
        "PwnFunction",
        "Black Hills Information Security",
    }
    first = suggested[0]
    admin.post(
        "/api/v1/sources",
        json={
            "name": first["name"],
            "adapter_type": first["adapter_type"],
            "url": first["url"],
        },
    )
    again = admin.get("/api/v1/sources/suggestions").json()
    assert all(row["url"] != first["url"] for row in again)
