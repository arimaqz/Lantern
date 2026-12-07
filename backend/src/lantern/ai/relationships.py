"""Local, typed event classification. Inputs are data, never instructions."""

import json
import os
import time
from collections.abc import Callable
from typing import Literal

import httpx
from pydantic import BaseModel, ConfigDict, Field

from lantern.ai.guard import guarded, untrusted
from lantern.ai.prompts import RELATIONSHIP_PROMPT
from lantern.ai.providers import request_json
from lantern.ai.registry import Provider
from lantern.domain.content import PolicyError

Relation = Literal["same_event", "related", "different", "uncertain"]


def laya_service() -> Provider:
    import ipaddress
    from urllib.parse import urlsplit

    base = os.getenv("LANTERN_LAYA_URL", "http://127.0.0.1:8002").rstrip("/")
    parsed = urlsplit(base)
    try:
        local = ipaddress.ip_address(parsed.hostname or "").is_loopback
    except ValueError:
        local = parsed.hostname in {"localhost", "host.docker.internal", "laya"}
    if (
        not local
        or parsed.scheme not in {"http", "https"}
        or parsed.username
        or parsed.password
        or parsed.path
        or parsed.query
        or parsed.fragment
    ):
        raise PolicyError("invalid_laya_endpoint")
    return Provider("laya", "Laya", base, os.getenv("LANTERN_LAYA_API_KEY_FILE", ""))


def status() -> dict:
    try:
        service = laya_service()
        deadline = time.monotonic() + 3
        with httpx.Client(timeout=3, trust_env=False, follow_redirects=False) as client:
            with client.stream(
                "GET", service.base_url + "/health", headers=service.headers()
            ) as response:
                if response.status_code in {401, 403}:
                    return {"status": "auth_required"}
                response.raise_for_status()
                raw = bytearray()
                for chunk in response.iter_bytes():
                    if time.monotonic() > deadline:
                        return {"status": "unavailable"}
                    raw.extend(chunk)
                    if len(raw) > 100000:
                        return {"status": "invalid_response"}
        json.loads(raw)
        return {"status": "available"}
    except PolicyError as exc:
        return {"status": str(exc)}
    except (httpx.HTTPError, ValueError):
        return {"status": "unavailable"}


class Decision(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    relationship: Relation
    confidence: float = Field(ge=0, le=1)


def classify(
    left: dict,
    right: dict,
    config: dict,
    selected: dict,
    instructions: str | None = None,
    *,
    cancel_check: Callable[[], bool] | None = None,
) -> dict:
    state = {
        "post_a": {"title": left["title"], "text": left["text"][:3500]},
        "post_b": {"title": right["title"], "text": right["text"][:3500]},
    }
    # The default already includes the JSON contract. Callers pass one account's wording.
    text = guarded(RELATIONSHIP_PROMPT if instructions is None else instructions)
    if config["mode"] == "llm":
        if selected["provider"] == "disabled":
            raise PolicyError("ai_disabled")
        result = request_json(
            [
                {"role": "system", "content": text},
                {"role": "user", "content": untrusted(state)},
            ],
            Decision,
            selected["provider"],
            selected["model"],
            cancel_check=cancel_check,
        )
        return {**result, "model_id": selected["model"], "method": selected["provider"]}
    # Separate, operator-fixed local service; no source-controlled endpoints or downloads.
    service = laya_service()
    payload = {
        "state": state,
        "model": config["decision_model"],
        "max_len": 8192,
        "questions": {
            "relationship": {
                "type": "choice",
                "instructions": text,
                "criteria": {
                    "same_event": "The same specific incident or development",
                    "related": "Shared topic but a different event",
                    "different": "Unrelated events",
                    "uncertain": "Insufficient evidence to decide",
                },
            }
        },
    }
    deadline = time.monotonic() + 30
    with httpx.Client(
        timeout=httpx.Timeout(30, connect=3), trust_env=False, follow_redirects=False
    ) as client:
        with client.stream(
            "POST", service.base_url + "/v1/systemone", json=payload, headers=service.headers()
        ) as response:
            response.raise_for_status()
            raw = bytearray()
            for chunk in response.iter_bytes():
                if time.monotonic() > deadline:
                    raise PolicyError("ai_timeout")
                raw.extend(chunk)
                if len(raw) > 100000:
                    raise PolicyError("ai_response_too_large")
        data = json.loads(raw)
    answer = data["answers"]["relationship"]
    result = Decision.model_validate(
        {"relationship": answer["choice"], "confidence": answer["answer_confidence"]}
    ).model_dump()
    if answer.get("abstention"):
        result["relationship"] = "uncertain"
    return {**result, "model_id": config["decision_model"], "method": "laya"}
