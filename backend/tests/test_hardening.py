"""Abuse protection and robustness of the public Stories endpoints, plus interview races."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from test_legacy import client, make_persona, signup  # noqa: F401 — fixtures/helpers


@pytest.fixture()
def app_client(tmp_path, monkeypatch):
    for key in ("AICREDITS_API_KEY", "GROQ_API_KEY", "VITE_GROQ_API_KEY", "GEMINI_API_KEY"):
        monkeypatch.setenv(key, "")
    monkeypatch.setenv("LEGACY_DATA_DIR", str(tmp_path))
    import main
    main._hits.clear()
    return main, TestClient(main.app)


def test_llm_proxy_is_rate_limited_per_client(app_client):
    main, c = app_client
    headers = {"X-Forwarded-For": "203.0.113.7"}
    codes = [c.post("/api/llm", json={"prompt": "hi"}, headers=headers).status_code for _ in range(61)]
    assert codes[:60] == [502] * 60  # no keys configured → provider error, but allowed through
    assert codes[60] == 429
    # A different visitor is unaffected.
    assert c.post("/api/llm", json={"prompt": "hi"}, headers={"X-Forwarded-For": "198.51.100.1"}).status_code == 502


def test_health_and_status_polling_are_never_rate_limited(app_client):
    main, c = app_client
    for _ in range(100):
        assert c.get("/api/health").status_code == 200
    assert c.get("/api/export/status/nope").status_code == 404


def test_llm_rejects_oversized_prompts(app_client):
    main, c = app_client
    assert c.post("/api/llm", json={"prompt": "x" * 120_001}).status_code == 422
    assert c.post("/api/llm", json={"prompt": ""}).status_code == 422


def test_llm_ignores_client_chosen_model(app_client, monkeypatch):
    main, c = app_client
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.setenv("GEMINI_TEXT_MODEL", "server-model")
    seen = {}

    def fake(prompt, model, json_mode, key):
        seen["model"] = model
        return '{"ok": true}'

    monkeypatch.setattr(main, "_call_gemini", fake)
    r = c.post("/api/llm", json={"prompt": "hi", "model": "some-expensive-model"})
    assert r.status_code == 200 and seen["model"] == "server-model"


def test_export_never_fetches_arbitrary_urls(tmp_path, monkeypatch):
    import compiler

    def boom(*a, **k):
        raise AssertionError("server must not fetch client-supplied URLs")

    monkeypatch.setattr(compiler.requests, "get", boom)
    for url in ("http://169.254.169.254/latest/meta-data/", "https://example.com/a.jpg", "/api/legacy/personas", "file:///etc/passwd"):
        out = compiler._download_media(url, tmp_path / "x.jpg", 1, "image")
        assert out.exists()  # placeholder image instead


def test_export_status_unknown_task_is_404(app_client):
    main, c = app_client
    assert c.get("/api/export/status/does-not-exist").status_code == 404
    assert c.get("/api/export/download/does-not-exist").status_code == 404


def test_transcribe_rejects_oversized_upload_without_reading_it_all(app_client):
    main, c = app_client
    big = b"\0" * (25 * 1024 * 1024 + 10)
    r = c.post("/api/transcribe", files={"file": ("a.webm", big, "audio/webm")})
    assert r.status_code == 413


def test_ending_an_interview_twice_saves_one_recording(client):  # noqa: F811
    h = signup(client, "owner@example.com", "Asha")
    pid = make_persona(client, h, passed=None).json()["id"]
    sid = client.post(f"/api/legacy/personas/{pid}/interview/sessions", json={}, headers=h).json()["session"]["id"]
    client.post(f"/api/legacy/interview/sessions/{sid}/turns", json={"text": "I was born in Nashik."}, headers=h)
    client.post(f"/api/legacy/interview/sessions/{sid}/turns", json={"text": "Near the river."}, headers=h)

    from legacy.lifestory import routes as lsr
    s = lsr._session_or_404(sid, _user(client, h))
    first = lsr.end_interview(dict(s))   # both calls see ended_at = NULL, like two racing requests
    second = lsr.end_interview(dict(s))
    assert first["recording_id"] and second["recording_id"] == first["recording_id"]
    recs = client.get(f"/api/legacy/personas/{pid}/recordings", headers=h).json()
    assert len([r for r in recs if r["id"] == first["recording_id"]]) == 1
    assert len(recs) == 1


def test_only_the_interviewer_or_owner_can_end_a_session(client):  # noqa: F811
    ho = signup(client, "owner@example.com", "Asha")
    pid = make_persona(client, ho, passed=None).json()["id"]
    client.post(f"/api/legacy/personas/{pid}/members", json={"email": "ed1@example.com", "role": "editor"}, headers=ho)
    client.post(f"/api/legacy/personas/{pid}/members", json={"email": "ed2@example.com", "role": "editor"}, headers=ho)
    h1, h2 = signup(client, "ed1@example.com", "One"), signup(client, "ed2@example.com", "Two")
    sid = client.post(f"/api/legacy/personas/{pid}/interview/sessions", json={"speaker": "family"}, headers=h1).json()["session"]["id"]
    assert client.post(f"/api/legacy/interview/sessions/{sid}/end", json={}, headers=h2).status_code == 403
    assert client.post(f"/api/legacy/interview/sessions/{sid}/end", json={}, headers=ho).status_code == 200


def _user(c, h):
    return c.get("/api/legacy/auth/me", headers=h).json()
