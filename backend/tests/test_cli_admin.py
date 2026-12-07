from pathlib import Path

import pytest
import sqlalchemy as sa

from lantern.cli import ensure_admin
from lantern.db import engine
from lantern.db.schema import users


def test_ensure_admin_creates_once_and_rejects_short_passwords():
    with pytest.raises(SystemExit):
        ensure_admin("bootstrap", "too-short")
    assert ensure_admin("bootstrap", "synthetic-admin-password") == "created"
    assert ensure_admin("bootstrap", "synthetic-admin-password") == "exists"
    with engine().begin() as db:
        role = db.scalar(sa.select(users.c.role).where(users.c.username == "bootstrap"))
    assert role == "admin"


def test_generate_password_file_roundtrip(tmp_path: Path):
    from lantern.cli import _password_from_file, _write_password

    path = tmp_path / "first-login.txt"
    _write_password(path, "synthetic-admin-password")
    assert _password_from_file(path) == "synthetic-admin-password"
    assert path.read_text(encoding="utf-8").endswith("\n")


def test_password_meets_policy():
    from lantern.cli import _password_meets_policy

    assert not _password_meets_policy("short")
    assert not _password_meets_policy(" synthetic-admin-password")
    assert _password_meets_policy("synthetic-admin-password")


def test_prepare_generate_password_replaces_invalid_file(tmp_path: Path):
    from lantern.cli import _password_from_file, _password_meets_policy, _write_password

    path = tmp_path / "first-login.txt"
    path.write_text("short\n", encoding="utf-8")
    assert not _password_meets_policy(_password_from_file(path))
    _write_password(path, "synthetic-admin-password-replaced")
    assert _password_meets_policy(_password_from_file(path))
