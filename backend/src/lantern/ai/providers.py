import json
import os
import time
from collections.abc import Callable

import httpx
from pydantic import BaseModel, ConfigDict, Field, field_validator

from lantern.ai.guard import (
    bounded_messages,
    check_model_name,
    guarded,
    plain_model_text,
    untrusted,
)
from lantern.ai.prompts import SUMMARY_PROMPT
from lantern.ai.registry import provider
from lantern.config import settings
from lantern.domain.content import PolicyError


class Summary(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    overview: str = Field(min_length=1, max_length=2000)
    key_points: list[str] = Field(max_length=8)
    uncertainties: list[str] = Field(max_length=8)

    @field_validator("overview", "key_points", "uncertainties")
    @classmethod
    def plain_text(cls, value):
        for part in value if isinstance(value, list) else [value]:
            plain_model_text(part)
        return value


def generate(
    title: str,
    text: str,
    selected_provider: str | None = None,
    selected_model: str | None = None,
    system_prompt: str | None = None,
    *,
    cancel_check: Callable[[], bool] | None = None,
) -> dict:
    cfg = settings()
    provider_name = selected_provider or cfg.ai_provider
    model = selected_model or cfg.ai_model
    if provider_name not in {"ollama", "lmstudio", "unsloth"} or not model:
        raise PolicyError("ai_disabled")
    if len(text.strip()) < 80:
        raise PolicyError("insufficient_content")
    messages = [
        {
            "role": "system",
            "content": guarded(SUMMARY_PROMPT if system_prompt is None else system_prompt),
        },
        {
            "role": "user",
            "content": untrusted(
                {
                    "title": title[:500],
                    "source_data": text[:16000],
                    "truncated": len(title) > 500 or len(text) > 16000,
                }
            ),
        },
    ]
    return request_json(messages, Summary, provider_name, model, cancel_check=cancel_check)


def request_json(
    messages: list[dict],
    schema: type[BaseModel],
    provider_name: str,
    model: str,
    *,
    cancel_check: Callable[[], bool] | None = None,
) -> dict:
    """Bounded local inference shared by summaries and typed decisions; no model tools."""
    check_model_name(model)
    bounded_messages(messages)
    configured = provider(provider_name)
    auth_headers = configured.headers()
    if provider_name == "unsloth" and os.getenv("LANTERN_UNSLOTH_TOOLS_DISABLED") != "1":
        raise PolicyError("unsloth_tools_policy_required")
    deadline = time.monotonic() + 120
    with httpx.Client(
        timeout=httpx.Timeout(120, connect=5), trust_env=False, follow_redirects=False
    ) as client:
        if provider_name == "ollama":
            url = configured.base_url + "/api/chat"
            payload = {
                "model": model,
                "messages": messages,
                "stream": False,
                "format": schema.model_json_schema(),
                "think": False,
                "options": {"num_predict": 2048},
            }
        else:
            url = configured.base_url + "/v1/chat/completions"
            payload = {
                "model": model,
                "messages": messages,
                "max_tokens": 2048,
                "stream": False,
                "response_format": {
                    "type": "json_schema",
                    "json_schema": {
                        "name": schema.__name__,
                        "strict": True,
                        "schema": schema.model_json_schema(),
                    },
                },
                "chat_template_kwargs": {"enable_thinking": False},
                "tool_choice": "none",
            }
            if provider_name == "unsloth":
                payload.update(enable_tools=False, enabled_tools=[])
        with client.stream("POST", url, json=payload, headers=auth_headers) as response:
            if response.status_code in {400, 404, 422}:
                raise PolicyError("ai_request_rejected_check_model")
            if response.status_code in {401, 403}:
                raise PolicyError("ai_auth_required")
            response.raise_for_status()
            raw = b""
            last_cancel_poll = 0.0
            for chunk in response.iter_bytes():
                if time.monotonic() > deadline:
                    raise PolicyError("ai_timeout")
                if cancel_check and time.monotonic() - last_cancel_poll >= 0.25:
                    last_cancel_poll = time.monotonic()
                    if cancel_check():
                        response.close()
                        raise PolicyError("cancelled")
                raw += chunk
                if len(raw) > 100000:
                    raise PolicyError("ai_response_too_large")
        data = json.loads(raw)
        content = _model_content(provider_name, data)
    return schema.model_validate_json(content).model_dump()


def _model_content(provider_name: str, data: object) -> str:
    """Read one text completion. Tool calls and unfinished output are discarded."""
    if not isinstance(data, dict):
        raise PolicyError("ai_invalid_response")
    if provider_name == "ollama":
        message = data.get("message")
        if not isinstance(message, dict):
            raise PolicyError("ai_invalid_response")
        if message.get("tool_calls"):
            raise PolicyError("ai_tool_call_rejected")
        if data.get("done_reason") == "length":
            raise PolicyError("ai_output_truncated")
        content = message.get("content")
    else:
        choices = data.get("choices")
        if not isinstance(choices, list) or not choices or not isinstance(choices[0], dict):
            raise PolicyError("ai_invalid_response")
        message = choices[0].get("message")
        if not isinstance(message, dict):
            raise PolicyError("ai_invalid_response")
        finish = choices[0].get("finish_reason")
        if (
            message.get("tool_calls")
            or message.get("function_call")
            or finish
            in {
                "tool_calls",
                "function_call",
            }
        ):
            raise PolicyError("ai_tool_call_rejected")
        if finish == "length":
            raise PolicyError("ai_output_truncated")
        content = message.get("content")
        # LM Studio's Qwen parser can place the complete grammar-constrained JSON
        # in reasoning_content. Validate the entire value; never extract snippets
        # or expose arbitrary reasoning text in summaries, logs or errors.
        if provider_name == "lmstudio" and not content:
            candidate = message.get("reasoning_content")
            if isinstance(candidate, str):
                content = candidate
    if not isinstance(content, str) or not content.strip():
        raise PolicyError("ai_empty_response")
    return content
