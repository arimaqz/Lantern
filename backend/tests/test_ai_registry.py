from unittest.mock import patch

import pytest

from lantern.ai.registry import provider
from lantern.domain.content import PolicyError


def test_all_three_integrations_are_exposed(admin):
    response = admin.get("/api/v1/ai/providers")
    assert {p["id"] for p in response.json()} == {"ollama", "lmstudio", "unsloth"}


def test_only_known_local_provider_urls(monkeypatch):
    monkeypatch.setenv("LANTERN_UNSLOTH_URL", "https://public-cloud.example.org")
    with pytest.raises(PolicyError, match="provider_must_be_local"):
        provider("unsloth")


def test_secret_reference_is_not_returned(admin, monkeypatch, tmp_path):
    secret = tmp_path / "key"
    secret.write_text("synthetic-secret-marker")
    monkeypatch.setenv("LANTERN_UNSLOTH_API_KEY_FILE", str(secret))
    response = admin.get("/api/v1/ai/providers")
    assert "synthetic-secret-marker" not in response.text
    assert str(secret) not in response.text


def test_active_model_selection_and_disable(admin):
    with patch(
        "lantern.services.ai_config.models",
        return_value={"status": "available", "models": ["local-fixture-model"]},
    ):
        result = admin.post(
            "/api/v1/ai/selection", json={"provider": "lmstudio", "model": "local-fixture-model"}
        )
        assert result.status_code == 200
        status = admin.get("/api/v1/ai/status").json()
        assert status["enabled"] is True and status["provider"] == "lmstudio"
        assert (
            admin.post(
                "/api/v1/ai/selection", json={"provider": "lmstudio", "model": "unknown"}
            ).status_code
            == 409
        )
    assert (
        admin.post("/api/v1/ai/selection", json={"provider": "disabled", "model": ""}).status_code
        == 200
    )
    assert admin.get("/api/v1/ai/status").json()["enabled"] is False


def test_no_arbitrary_provider_proxy(admin):
    assert admin.get("/api/v1/ai/models?provider=http://127.0.0.1").status_code == 422
