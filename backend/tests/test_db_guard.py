import os
import subprocess
import sys
import uuid
from pathlib import Path


def test_db_guard_refuses_conflicting_database_file(tmp_path, monkeypatch):
    name = "lantern_test_" + uuid.uuid4().hex
    other = "lantern_test_" + uuid.uuid4().hex
    env_url = f"postgresql+psycopg://lantern_owner:unused@127.0.0.1:55433/{name}"
    file_url = f"postgresql+psycopg://lantern_owner:unused@127.0.0.1:55433/{other}"
    file_path = tmp_path / "runtime.url"
    file_path.write_text(file_url, encoding="utf-8")
    script = f"""
import os
os.environ["LANTERN_TEST_MODE"] = "1"
os.environ["DATABASE_URL"] = {env_url!r}
os.environ["LANTERN_DATABASE_URL_FILE"] = {str(file_path)!r}
from lantern.testing.db_guard import assert_disposable_test_database
assert_disposable_test_database()
"""
    result = subprocess.run(
        [sys.executable, "-c", script],
        cwd=str(Path(__file__).parents[1]),
        env={
            **os.environ,
            "PYTHONPATH": str(Path(__file__).parents[1] / "src"),
            "LANTERN_TEST_MODE": "1",
            "DATABASE_URL": env_url,
            "LANTERN_DATABASE_URL_FILE": str(file_path),
        },
        capture_output=True,
        text=True,
    )
    assert result.returncode != 0
    assert "same database" in (result.stdout + result.stderr).lower()


def test_watermark_uses_frozen_window_end():
    from lantern.jobs.cve_sync import parse_nvd_timestamp, watermark_after_window_end

    end = "2026-11-10T08:00:00.000Z"
    watermark = watermark_after_window_end(end)
    assert watermark == "2026-11-10T07:00:00.000Z"
    assert parse_nvd_timestamp(watermark) < parse_nvd_timestamp(end)
