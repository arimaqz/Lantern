import json
from unittest.mock import patch

import httpx
import sqlalchemy as sa

from lantern.ai.guard import POLICY, guarded
from lantern.ai.prompts import PROMPTS
from lantern.config import settings
from lantern.db import engine
from lantern.db.schema import audit, entries, items, jobs, now, revisions, users
from lantern.domain.content import fingerprint
from lantern.jobs.worker import run_once
from lantern.services.reader import add_source, enqueue


def test_builtin_prompts_fit_a_small_model_and_keep_older_summaries(admin):
    from lantern.ai.prompts import PRIOR_VERSIONS, accepted_versions, version_for

    for key, spec in PROMPTS.items():
        assert len(spec["body"]) <= 2000
        assert "http" not in spec["body"].lower()
        current = version_for(key, spec["body"])
        assert current not in PRIOR_VERSIONS[key]
        assert PRIOR_VERSIONS[key] <= accepted_versions(key, spec["body"])
        assert current in accepted_versions(key, spec["body"])


def test_prompt_edits_stay_on_one_account(admin):
    listed = admin.get("/api/v1/ai/prompts")
    assert listed.status_code == 200, listed.text
    prompts = {item["key"]: item for item in listed.json()["prompts"]}
    assert set(prompts) == {"summary", "daily", "relationship"}
    for key, spec in PROMPTS.items():
        assert prompts[key]["body"] == spec["body"]
        assert prompts[key]["default_body"] == spec["body"]
        assert prompts[key]["customized"] is False
    custom = prompts["summary"]["default_body"] + " Prefer one sentence."
    saved = admin.put("/api/v1/ai/prompts/summary", json={"body": custom})
    assert saved.status_code == 200, saved.text
    assert saved.json()["customized"] is True
    assert saved.json()["body"] == custom
    created = admin.post(
        "/api/v1/users",
        json={
            "username": "reader",
            "password": "synthetic-test-password-only",
            "role": "reader",
            "display_name": "Reader",
        },
    )
    assert created.status_code == 201, created.text
    login = admin.post(
        "/api/v1/auth/login",
        json={"username": "reader", "password": "synthetic-test-password-only"},
    )
    admin.headers["x-csrf-token"] = login.json()["csrf_token"]
    theirs = {item["key"]: item for item in admin.get("/api/v1/ai/prompts").json()["prompts"]}
    assert theirs["summary"]["body"] == PROMPTS["summary"]["body"]
    assert theirs["summary"]["customized"] is False
    assert theirs["daily"]["body"] == PROMPTS["daily"]["body"]
    login = admin.post(
        "/api/v1/auth/login",
        json={"username": "testadmin", "password": "synthetic-test-password-only"},
    )
    admin.headers["x-csrf-token"] = login.json()["csrf_token"]
    again = {item["key"]: item for item in admin.get("/api/v1/ai/prompts").json()["prompts"]}
    assert again["summary"]["body"] == custom
    restored = admin.post("/api/v1/ai/prompts/summary/reset")
    assert restored.status_code == 200, restored.text
    assert restored.json()["customized"] is False
    assert restored.json()["body"] == PROMPTS["summary"]["body"]
    with engine().connect() as db:
        recorded = db.scalars(sa.select(audit.c.target_id).where(audit.c.action.like("ai.prompt%")))
        assert set(recorded) == {"summary"}


def test_prompt_writes_are_bounded(admin):
    token = admin.headers.pop("x-csrf-token")
    assert (
        admin.put("/api/v1/ai/prompts/summary", json={"body": "Keep it short."}).status_code == 403
    )
    admin.headers["x-csrf-token"] = token
    assert admin.put("/api/v1/ai/prompts/summary", json={"body": "   "}).status_code == 422
    assert admin.put("/api/v1/ai/prompts/summary", json={"body": "x" * 4001}).status_code == 422
    hidden = PROMPTS["summary"]["body"] + "\u202ehidden"
    assert admin.put("/api/v1/ai/prompts/summary", json={"body": hidden}).status_code == 422
    assert (
        admin.put(
            "/api/v1/ai/prompts/summary",
            json={"body": PROMPTS["summary"]["body"] + "\u0000"},
        ).status_code
        == 422
    )
    assert admin.put("/api/v1/ai/prompts/other", json={"body": "Keep it short."}).status_code == 404
    assert admin.post("/api/v1/ai/prompts/other/reset").status_code == 404


def _article(actor):
    src = add_source(
        {
            "name": "Prompt fixture",
            "url": "https://example.org/prompt-feed",
            "adapter_type": "rss",
            "interval_seconds": 900,
        },
        actor,
    )
    content = "Synthetic article text for prompt testing. No actual vulnerability is asserted. " * 3
    hash_value = fingerprint("Prompt report", content)
    with engine().begin() as db:
        identity = db.scalar(
            items.insert()
            .values(
                canonical_url="https://example.org/prompt",
                title="Prompt report",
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
                original_url="https://example.org/prompt",
            )
        )
        db.execute(
            revisions.insert().values(
                item_id=identity,
                content_hash=hash_value,
                title="Prompt report",
                text=content,
                observed_at=now(),
            )
        )
    return identity


def test_summary_jobs_do_not_block_another_account(admin):
    created = admin.post(
        "/api/v1/users",
        json={
            "username": "reader",
            "password": "synthetic-test-password-only",
            "role": "reader",
            "display_name": "Reader",
        },
    )
    assert created.status_code == 201, created.text
    with engine().connect() as db:
        admin_id = db.scalar(sa.select(users.c.id).where(users.c.username == "testadmin"))
        reader_id = db.scalar(sa.select(users.c.id).where(users.c.username == "reader"))
    identity = _article(admin_id)
    first = enqueue("summary", admin_id, item_id=identity)
    second = enqueue("summary", reader_id, item_id=identity)
    assert first["id"] != second["id"]
    assert first["status"] == "queued" and second["status"] == "queued"
    with engine().connect() as db:
        queued = db.scalars(
            sa.select(jobs.c.owner_id).where(jobs.c.kind == "summary", jobs.c.item_id == identity)
        ).all()
    assert set(queued) == {admin_id, reader_id}


def test_each_account_summary_uses_its_own_prompt(admin, monkeypatch):
    marker = "Prefer one sentence."
    monkeypatch.setenv("LANTERN_AI_PROVIDER", "ollama")
    monkeypatch.setenv("LANTERN_AI_MODEL", "synthetic-test-model")
    settings.cache_clear()
    custom = PROMPTS["summary"]["body"] + " " + marker
    assert admin.put("/api/v1/ai/prompts/summary", json={"body": custom}).status_code == 200
    created = admin.post(
        "/api/v1/users",
        json={
            "username": "reader",
            "password": "synthetic-test-password-only",
            "role": "reader",
            "display_name": "Reader",
        },
    )
    assert created.status_code == 201, created.text
    with engine().connect() as db:
        admin_id = db.scalar(sa.select(users.c.id).where(users.c.username == "testadmin"))
        reader_id = db.scalar(sa.select(users.c.id).where(users.c.username == "reader"))
    identity = _article(admin_id)
    seen = []

    def handler(request):
        payload = json.loads(request.content)
        system = payload["messages"][0]["content"]
        seen.append(system)
        overview = (
            "Custom wording was used for this account."
            if marker in system
            else "Built-in wording was used for this account."
        )
        return httpx.Response(
            200,
            json={
                "message": {
                    "content": json.dumps(
                        {
                            "overview": overview,
                            "key_points": ["Synthetic only."],
                            "uncertainties": [],
                        }
                    )
                }
            },
        )

    real_client = httpx.Client
    try:
        with patch(
            "lantern.ai.providers.httpx.Client",
            side_effect=lambda **kw: real_client(transport=httpx.MockTransport(handler), **kw),
        ):
            enqueue("summary", admin_id, item_id=identity)
            assert run_once("summary")
            assert admin.get(f"/api/v1/items/{identity}").json()["summary"]["body"]["overview"] == (
                "Custom wording was used for this account."
            )
            login = admin.post(
                "/api/v1/auth/login",
                json={"username": "reader", "password": "synthetic-test-password-only"},
            )
            admin.headers["x-csrf-token"] = login.json()["csrf_token"]
            assert admin.get(f"/api/v1/items/{identity}").json()["summary"] is None
            queued = enqueue("summary", reader_id, item_id=identity)
            assert queued["status"] == "queued"
            assert run_once("summary")
            assert admin.get(f"/api/v1/items/{identity}").json()["summary"]["body"]["overview"] == (
                "Built-in wording was used for this account."
            )
            login = admin.post(
                "/api/v1/auth/login",
                json={"username": "testadmin", "password": "synthetic-test-password-only"},
            )
            admin.headers["x-csrf-token"] = login.json()["csrf_token"]
            assert admin.get(f"/api/v1/items/{identity}").json()["summary"]["body"]["overview"] == (
                "Custom wording was used for this account."
            )
        assert seen == [guarded(custom), guarded(PROMPTS["summary"]["body"])]
        assert all(item.endswith(POLICY) for item in seen)
    finally:
        settings.cache_clear()
