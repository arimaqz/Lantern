import ipaddress
import json
import os
import time
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

import httpx

from lantern.config import settings
from lantern.domain.content import PolicyError


@dataclass(frozen=True)
class Provider:
    name: str
    label: str
    base_url: str
    key_file: str

    def headers(self) -> dict[str, str]:
        if self.key_file:
            try:
                token = Path(self.key_file).read_text().strip()
            except OSError:
                raise PolicyError("provider_key_unavailable") from None
            if not token or len(token) > 4096 or any(c.isspace() for c in token):
                raise PolicyError("provider_key_invalid")
            return {"Authorization": "Bearer " + token}
        if self.name == "unsloth":
            raise PolicyError("provider_key_required")
        return {}


def provider(name: str) -> Provider:
    defaults = {
        "ollama": ("Ollama", "http://127.0.0.1:11434"),
        "lmstudio": ("LM Studio", "http://127.0.0.1:1234"),
        "unsloth": ("Unsloth Desktop", "http://127.0.0.1:8888"),
    }
    if name not in defaults:
        raise PolicyError("unknown_provider")
    label, default_url = defaults[name]
    cfg = settings()
    base = os.getenv(
        f"LANTERN_{name.upper()}_URL",
        cfg.ai_url if cfg.ai_provider == name and os.getenv("LANTERN_AI_URL") else default_url,
    ).rstrip("/")
    value = urlsplit(base)
    if (
        value.scheme not in {"http", "https"}
        or not value.hostname
        or value.username
        or value.password
        or value.query
        or value.fragment
        or value.path not in {"", "/"}
    ):
        raise PolicyError("invalid_local_provider_url")
    host = value.hostname
    try:
        addr = ipaddress.ip_address(host)
        allowed = addr.is_private or addr.is_loopback
    except ValueError:
        allowed = host in {"localhost", "host.docker.internal"} or (
            "." not in host and host.replace("-", "").isalnum()
        )
    if not allowed:
        raise PolicyError("provider_must_be_local")
    return Provider(name, label, base, os.getenv(f"LANTERN_{name.upper()}_API_KEY_FILE", ""))


_cache: dict[str, tuple[float, dict]] = {}


def models(name: str, force: bool = False) -> dict:
    value = provider(name)
    cache_key = name + value.base_url + value.key_file
    if not force and cache_key in _cache and time.monotonic() - _cache[cache_key][0] < 30:
        return _cache[cache_key][1]
    result: dict = {"provider": name, "label": value.label, "status": "unavailable", "models": []}
    try:
        headers = value.headers()
        endpoint = "/api/tags" if name == "ollama" else "/v1/models"
        with httpx.Client(timeout=3, trust_env=False, follow_redirects=False) as client:
            with client.stream("GET", value.base_url + endpoint, headers=headers) as response:
                if response.status_code in {401, 403}:
                    result["status"] = "auth_required"
                else:
                    response.raise_for_status()
                    raw = b""
                    for chunk in response.iter_bytes():
                        raw += chunk
                        if len(raw) > 100000:
                            raise PolicyError("model_list_too_large")
                    data = json.loads(raw)
                    if not isinstance(data, dict):
                        result["status"] = "malformed_response"
                        _cache[cache_key] = (time.monotonic(), result)
                        return result
                    raw_models = (
                        data.get("models", []) if name == "ollama" else data.get("data", [])
                    )
                    if not isinstance(raw_models, list):
                        result["status"] = "malformed_response"
                        _cache[cache_key] = (time.monotonic(), result)
                        return result
                    window = raw_models[:100]
                    if any(not isinstance(entry, dict) for entry in window):
                        result["status"] = "malformed_response"
                        _cache[cache_key] = (time.monotonic(), result)
                        return result
                    names = [
                        str(entry.get("name") or entry.get("id"))
                        for entry in window
                        if entry.get("name") or entry.get("id")
                    ]
                    result.update(
                        status="available",
                        models=[
                            n for n in names if len(n) <= 200 and not any(c.isspace() for c in n)
                        ],
                    )
    except PolicyError as exc:
        result["status"] = str(exc)
    except (httpx.HTTPError, ValueError, KeyError, TypeError):
        result["status"] = "unavailable"
    _cache[cache_key] = (time.monotonic(), result)
    return result
