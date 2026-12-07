import os
from pathlib import Path

import pytest
import sqlalchemy as sa
from alembic.config import Config
from fastapi.testclient import TestClient

from alembic import command
from lantern.db import engine
from lantern.db.schema import metadata, users
from lantern.security.auth import hasher
from lantern.testing.db_guard import assert_disposable_test_database


@pytest.fixture(scope="session", autouse=True)
def database():
    os.environ["LANTERN_TEST_MODE"] = "1"
    # Tests use one disposable URL unless a case sets an elevated maintenance role explicitly.
    os.environ.pop("LANTERN_MAINTENANCE_DATABASE_URL_FILE", None)
    from lantern.config import settings

    settings.cache_clear()
    assert_disposable_test_database()
    cfg = Config(str(Path(__file__).parents[1] / "alembic.ini"))
    command.upgrade(cfg, "head")
    yield


@pytest.fixture(autouse=True)
def clean(database):
    assert_disposable_test_database()
    with engine().begin() as db:
        names = ", ".join('"' + t.name + '"' for t in metadata.sorted_tables)
        db.execute(sa.text(f"TRUNCATE {names} CASCADE"))


@pytest.fixture
def client():
    from lantern.api.main import app

    with TestClient(app, base_url=os.environ.get("LANTERN_ORIGIN", "http://127.0.0.1:8080")) as c:
        yield c


@pytest.fixture
def admin(client):
    password = "synthetic-test-password-only"
    with engine().begin() as db:
        db.execute(
            users.insert().values(
                username="testadmin", password_hash=hasher.hash(password), role="admin"
            )
        )
    from lantern.config import settings

    client.headers["origin"] = settings().origin
    result = client.post("/api/v1/auth/login", json={"username": "testadmin", "password": password})
    assert result.status_code == 200
    client.headers["x-csrf-token"] = result.json()["csrf_token"]
    return client
