from unittest.mock import patch

import sqlalchemy as sa
from fastapi.testclient import TestClient

from lantern.api.main import app, install_default_sources
from lantern.config import settings
from lantern.db import engine
from lantern.db.schema import sources


def test_catalog_startup_survives_nvd_failure(database, monkeypatch):
    monkeypatch.delenv("LANTERN_TEST_MODE", raising=False)
    settings.cache_clear()
    called = {"nvd": False, "defaults": False}

    def fail_nvd(db):
        called["nvd"] = True
        raise RuntimeError("synthetic nvd bootstrap failure")

    def mark_defaults(_db):
        called["defaults"] = True

    with (
        patch("lantern.api.main.archive_retired_catalog_urls", lambda db: None),
        patch("lantern.api.main.ensure_default_sources", mark_defaults),
        patch("lantern.api.main.archive_retired_cve_news_urls", lambda db: None),
        patch("lantern.api.main.apply_cve_news_url_migrations", lambda db: None),
        patch("lantern.api.main.ensure_cve_news_sources", lambda db: None),
        patch("lantern.api.main.apply_registry_feed_policy", lambda db: None),
        patch("lantern.api.main.ensure_nvd_catalog_source", fail_nvd),
        patch("lantern.api.main.dedupe_cve_catalog_rows", lambda db: None),
        patch("lantern.jobs.cve_sync.queue_cve_sync", lambda: 0),
    ):
        install_default_sources()
    assert called["defaults"] is True
    assert called["nvd"] is True
    with TestClient(app, base_url=settings().origin) as client:
        assert client.get("/api/v1/health/live").status_code == 200


def test_catalog_startup_queue_isolated(database, monkeypatch):
    monkeypatch.delenv("LANTERN_TEST_MODE", raising=False)
    settings.cache_clear()
    with (
        patch("lantern.api.main.archive_retired_catalog_urls", lambda db: None),
        patch("lantern.api.main.ensure_default_sources", lambda db: None),
        patch("lantern.api.main.archive_retired_cve_news_urls", lambda db: None),
        patch("lantern.api.main.apply_cve_news_url_migrations", lambda db: None),
        patch("lantern.api.main.ensure_cve_news_sources", lambda db: None),
        patch("lantern.api.main.apply_registry_feed_policy", lambda db: None),
        patch("lantern.api.main.ensure_nvd_catalog_source", lambda db: None),
        patch("lantern.api.main.dedupe_cve_catalog_rows", lambda db: None),
        patch("lantern.jobs.cve_sync.queue_cve_sync", side_effect=RuntimeError("queue failed")),
    ):
        install_default_sources()
    with engine().connect() as db:
        assert db.scalar(sa.select(sa.func.count()).select_from(sources)) == 0
