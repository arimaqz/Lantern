import json
from unittest.mock import patch

import httpx
import pytest
import sqlalchemy as sa

from lantern.config import settings
from lantern.db import engine
from lantern.db.schema import entries, items, now, revisions, users
from lantern.domain.content import fingerprint
from lantern.jobs.worker import run_once
from lantern.services.reader import add_source, enqueue


@pytest.mark.parametrize("provider", ["ollama", "lmstudio", "unsloth"])
def test_local_provider_job_and_backend_citations(admin, monkeypatch, provider, tmp_path):
    monkeypatch.setenv("LANTERN_AI_PROVIDER", provider)
    monkeypatch.setenv("LANTERN_AI_MODEL", "synthetic-test-model")
    if provider == "unsloth":
        key_file = tmp_path / "unsloth-key"
        key_file.write_text("synthetic-unsloth-test-key")
        monkeypatch.setenv("LANTERN_UNSLOTH_API_KEY_FILE", str(key_file))
        monkeypatch.setenv("LANTERN_UNSLOTH_TOOLS_DISABLED", "1")
    settings.cache_clear()
    with engine().begin() as db:
        actor = db.scalar(sa.select(users.c.id))
    src = add_source(
        {
            "name": "AI fixture",
            "url": "https://example.org/feed",
            "adapter_type": "rss",
            "interval_seconds": 900,
        },
        actor,
    )
    content = (
        "Synthetic article text for provider testing. No actual vulnerability is asserted. " * 3
    )
    hash_value = fingerprint("Test report", content)
    with engine().begin() as db:
        identity = db.scalar(
            items.insert()
            .values(
                canonical_url="https://example.org/original",
                title="Test report",
                text=content,
                content_hash=hash_value,
                first_seen_at=now(),
                published_at=now(),
                last_seen_at=now(),
            )
            .returning(items.c.id)
        )
        db.execute(
            entries.insert().values(
                source_id=src["id"],
                item_id=identity,
                external_key="1",
                original_url="https://example.org/original",
            )
        )
        db.execute(
            revisions.insert().values(
                item_id=identity,
                content_hash=hash_value,
                title="Test report",
                text=content,
                observed_at=now(),
            )
        )
    body = {
        "overview": "The source describes a synthetic test report.",
        "key_points": ["No actual vulnerability is asserted."],
        "uncertainties": [],
    }
    seen = []

    def handler(request):
        seen.append(request)
        payload = json.loads(request.content)
        assert "tools" not in payload
        if provider == "unsloth":
            assert payload["enable_tools"] is False and payload["enabled_tools"] == []
            assert request.headers["authorization"] == "Bearer synthetic-unsloth-test-key"
        output = (
            {"message": {"content": json.dumps(body)}}
            if provider == "ollama"
            else {"choices": [{"message": {"content": json.dumps(body)}}]}
        )
        return httpx.Response(200, json=output)

    real_client = httpx.Client
    try:
        with patch(
            "lantern.ai.providers.httpx.Client",
            side_effect=lambda **kw: real_client(transport=httpx.MockTransport(handler), **kw),
        ):
            enqueue("summary", actor, item_id=identity)
            run_once("summary")
        detail = admin.get(f"/api/v1/items/{identity}").json()
        assert detail["summary"]["original_urls"] == ["https://example.org/original"]
        assert detail["summary"]["model_id"] == "synthetic-test-model"
        assert detail["summary"]["stale"] is False
        assert len(seen) == 1
        cached = enqueue("summary", actor, item_id=identity)
        assert cached["status"] == "succeeded" and cached["result"]["cached"] is True
        assert not run_once("summary")
        forced = enqueue("summary", actor, item_id=identity, force=True)
        assert forced["status"] == "queued"
        assert forced.get("result") is None
        with engine().begin() as db:
            db.execute(
                items.update().where(items.c.id == identity).values(content_hash="new-input")
            )
        assert admin.get(f"/api/v1/items/{identity}").json()["summary"]["stale"] is True
    finally:
        settings.cache_clear()
