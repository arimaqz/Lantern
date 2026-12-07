import json

import httpx
import pytest

from lantern.ai.providers import Summary, request_json
from lantern.domain.content import PolicyError


def test_request_json_closes_stream_when_cancelled(monkeypatch):
    payload = {
        "choices": [
            {
                "message": {
                    "content": json.dumps(
                        {
                            "overview": "Synthetic overview text for cancel test.",
                            "key_points": ["one"],
                            "uncertainties": [],
                        }
                    )
                },
                "finish_reason": "stop",
            }
        ]
    }
    captured: dict[str, object] = {}

    class FakeStream:
        def __init__(self):
            self.closed = False
            self._chunks = [b"x" * 4, b"y" * 4, json.dumps(payload).encode()]

        def iter_bytes(self, chunk_size=None):
            yield from self._chunks

        def close(self):
            self.closed = True

    class FakeResponse:
        status_code = 200

        def __init__(self):
            self.stream = FakeStream()

        def raise_for_status(self):
            return None

        def iter_bytes(self, chunk_size=None):
            return self.stream.iter_bytes(chunk_size)

        def close(self):
            self.stream.close()

    class FakeClient:
        def __init__(self, *args, **kwargs):
            self.response = FakeResponse()
            captured["response"] = self.response

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return None

        def stream(self, *args, **kwargs):
            response = self.response

            class Ctx:
                def __enter__(self):
                    return response

                def __exit__(self, *args):
                    return None

            return Ctx()

    monkeypatch.setattr(httpx, "Client", FakeClient)

    class Cfg:
        base_url = "http://127.0.0.1:1"

        def headers(self):
            return {}

    monkeypatch.setattr("lantern.ai.providers.provider", lambda name: Cfg())
    polls = {"n": 0}
    clock = {"t": 0.0}

    def monotonic():
        clock["t"] += 0.5
        return clock["t"]

    monkeypatch.setattr("lantern.ai.providers.time.monotonic", monotonic)

    def cancel_check():
        polls["n"] += 1
        return polls["n"] > 1

    with pytest.raises(PolicyError, match="cancelled"):
        request_json(
            [{"role": "user", "content": "hi"}],
            Summary,
            "lmstudio",
            "test-model",
            cancel_check=cancel_check,
        )
    response = captured["response"]
    assert isinstance(response, FakeResponse)
    assert response.stream.closed
