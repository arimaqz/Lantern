"""Title-only fallback and cancel behaviour for daily summaries."""

import httpx

from lantern.domain.content import PolicyError
from lantern.jobs.worker import run_once
from lantern.services import daily, reader
from tests.test_lantern import actor, ingest


def test_cancelled_daily_inference_does_not_publish(admin, monkeypatch):
    ingest(admin)
    monkeypatch.setattr(
        daily,
        "selection",
        lambda: {"provider": "lmstudio", "model": "fixture"},
    )
    monkeypatch.setattr(
        daily,
        "request_json",
        lambda *a, **k: (_ for _ in ()).throw(PolicyError("cancelled")),
    )
    before = len(reader.briefing_list(actor()))
    daily.enqueue(actor(), "UTC")
    assert run_once("daily_summary")
    assert len(reader.briefing_list(actor())) == before


def test_inference_transport_failure_names_reason_and_lists_cves(admin, monkeypatch):
    ingest(admin)
    monkeypatch.setattr(
        daily,
        "selection",
        lambda: {"provider": "lmstudio", "model": "fixture"},
    )
    monkeypatch.setattr(
        daily,
        "request_json",
        lambda *a, **k: (_ for _ in ()).throw(httpx.ConnectError("synthetic")),
    )
    daily.enqueue(actor(), "UTC")
    assert run_once("daily_summary")
    body = reader.briefing_list(actor())[0]["body"]
    assert body["kind"] == "title_digest"
    assert "could not be reached" in body["coverage"]
