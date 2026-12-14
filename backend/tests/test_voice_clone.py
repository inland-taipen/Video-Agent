"""Recreated voice (voice cloning): consent, permissions, sample prep, providers, cache, fallback, removal.

Provider HTTP is faked — no real Fish Audio / Inworld calls are made.
"""
from __future__ import annotations

import base64
import json
import shutil
import subprocess

import msgpack
import pytest

from legacy.providers import voice as voices
from legacy.providers.http import ProviderError
from test_legacy import client, make_persona, signup  # noqa: F401 — fixtures/helpers

pytestmark = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg needed to prepare voice samples")


class FakeResp:
    def __init__(self, status=200, content=b"", js=None, ctype="audio/mpeg"):
        self.status_code = status
        self.content = content if js is None else json.dumps(js).encode()
        self.text = self.content.decode("latin1")
        self.headers = {"content-type": "application/json" if js is not None else ctype}

    def json(self):
        return json.loads(self.content)


@pytest.fixture()
def fake_http(monkeypatch):
    calls = {"post": [], "delete": [], "reject_reference_id": False}

    def post(url, **kw):
        calls["post"].append((url, kw))
        if url.endswith("/model"):
            return FakeResp(201, js={"_id": "fish-model-1", "state": "trained"})
        if url.endswith("/v1/tts"):
            ctype = kw["headers"]["Content-Type"]
            if ctype == "application/json" and calls["reject_reference_id"]:
                raise ProviderError("HTTP 402: custom voices need a paid model", retryable=False)
            return FakeResp(200, content=b"ID3-fake-mp3-" + ctype.encode())
        if url.endswith("voices:clone"):
            return FakeResp(200, js={"voice": {"voiceId": "ws__granddad", "source": "IVC"}})
        if url.endswith("/tts/v1/voice"):
            return FakeResp(200, js={"audioContent": base64.b64encode(b"ID3-inworld").decode()})
        raise AssertionError(f"unexpected POST {url}")

    monkeypatch.setattr(voices, "post", post)
    monkeypatch.setattr(voices.requests, "delete", lambda url, **kw: calls["delete"].append(url) or FakeResp(200, js={}))
    return calls


def tone(tmp_path, seconds=40, name="speech.mp3") -> bytes:
    out = tmp_path / name
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "lavfi", "-i", f"sine=frequency=180:duration={seconds}",
                    "-af", "volume=0.5", str(out)], check=True)
    return out.read_bytes()


def setup_persona(c, tmp_path):
    h = signup(c, "owner@example.com", "Asha")
    pid = make_persona(c, h).json()["id"]
    r = c.post(f"/api/legacy/personas/{pid}/recordings", headers=h,
               data={"title": "Dadaji on the railway", "speaker_mode": "solo"},
               files={"file": ("rail.mp3", tone(tmp_path), "audio/mpeg")})
    assert r.status_code == 200, r.text
    return h, pid, r.json()["id"]


def clone(c, h, pid, **data):
    body = {"consent_accepted": "true", **data}
    files = body.pop("files", None)
    return c.post(f"/api/legacy/personas/{pid}/voice/clone", headers=h, data=body, files=files)


def test_cloning_needs_a_configured_provider(client, tmp_path, monkeypatch):
    monkeypatch.setenv("FISH_AUDIO_API_KEY", "")
    monkeypatch.setenv("INWORLD_API_KEY", "")
    h, pid, rid = setup_persona(client, tmp_path)
    assert client.get(f"/api/legacy/personas/{pid}/voice", headers=h).json()["can_clone"] is False
    r = clone(client, h, pid, recording_id=rid)
    assert r.status_code == 503 and "FISH_AUDIO_API_KEY" in r.json()["detail"]


def test_clone_from_recording_end_to_end(client, tmp_path, monkeypatch, fake_http):
    monkeypatch.setenv("FISH_AUDIO_API_KEY", "fk")
    h, pid, rid = setup_persona(client, tmp_path)

    st = client.get(f"/api/legacy/personas/{pid}/voice", headers=h).json()
    assert st["can_clone"] and st["clone_provider"] == "fish" and st["current"] is None
    assert st["candidates"][0]["id"] == rid

    assert clone(client, h, pid, recording_id=rid, consent_accepted="false").status_code == 400
    r = clone(client, h, pid, recording_id=rid, start="2", seconds="20")
    assert r.status_code == 200, r.text
    p = r.json()
    assert p["voice_provider"] == "fish"
    assert p["voice"]["source"]["title"] == "Dadaji on the railway"
    assert 10 <= p["voice"]["sample_seconds"] <= 21
    assert "clone" not in p["voice_config"]  # provider ids and sample location stay server-side

    # Fish got a private, fast-trained model with a WAV sample.
    url, kw = fake_http["post"][0]
    assert url.endswith("/model") and kw["data"]["visibility"] == "private" and kw["data"]["train_mode"] == "fast"
    assert kw["files"][0][1][1][:4] == b"RIFF"

    # A separate voice-clone consent was recorded.
    full = client.get(f"/api/legacy/personas/{pid}", headers=h).json()
    assert [c["kind"] for c in full["consents"]] == ["persona_creation", "voice_clone"]

    # Speaking uses the saved voice on the free model; the same sentence is cached.
    n = len(fake_http["post"])
    s1 = client.post(f"/api/legacy/personas/{pid}/speak", headers=h, json={"text": "Hello beta."})
    assert s1.status_code == 200 and s1.content.startswith(b"ID3") and s1.headers["x-ai-generated"] == "true"
    _, kw = fake_http["post"][n]
    assert kw["headers"]["model"] == "s3-pro-free" and json.loads(kw["data"])["reference_id"] == "fish-model-1"
    s2 = client.post(f"/api/legacy/personas/{pid}/speak", headers=h, json={"text": "Hello beta."})
    assert s2.content == s1.content and len(fake_http["post"]) == n + 1


def test_free_model_rejecting_saved_voice_falls_back_to_sample(client, tmp_path, monkeypatch, fake_http):
    monkeypatch.setenv("FISH_AUDIO_API_KEY", "fk")
    h, pid, rid = setup_persona(client, tmp_path)
    assert clone(client, h, pid, recording_id=rid).status_code == 200
    fake_http["reject_reference_id"] = True
    r = client.post(f"/api/legacy/personas/{pid}/speak", headers=h, json={"text": "Namaste."})
    assert r.status_code == 200 and r.content.endswith(b"application/msgpack")
    _, kw = fake_http["post"][-1]
    body = msgpack.unpackb(kw["data"])
    assert body["text"] == "Namaste." and body["references"][0]["audio"][:4] == b"RIFF"


def test_only_the_owner_can_clone_or_remove(client, tmp_path, monkeypatch, fake_http):
    monkeypatch.setenv("FISH_AUDIO_API_KEY", "fk")
    h, pid, rid = setup_persona(client, tmp_path)
    for role, email in (("editor", "ed@example.com"), ("listener", "li@example.com")):
        client.post(f"/api/legacy/personas/{pid}/members", headers=h, json={"email": email, "role": role, "relationship": "cousin"})
        other = signup(client, email, role)
        assert clone(client, other, pid, recording_id=rid).status_code == 403
        assert client.delete(f"/api/legacy/personas/{pid}/voice", headers=other).status_code == 403
    stranger = signup(client, "x@example.com", "X")
    assert client.get(f"/api/legacy/personas/{pid}/voice", headers=stranger).status_code in (403, 404)


def test_short_or_bad_samples_get_a_clear_message(client, tmp_path, monkeypatch, fake_http):
    monkeypatch.setenv("FISH_AUDIO_API_KEY", "fk")
    h, pid, _ = setup_persona(client, tmp_path)
    r = clone(client, h, pid, files={"file": ("short.mp3", tone(tmp_path, 4, "short.mp3"), "audio/mpeg")})
    assert r.status_code == 400 and "at least" in r.json()["detail"]
    r = clone(client, h, pid, files={"file": ("junk.mp3", b"not audio at all", "audio/mpeg")})
    assert r.status_code == 400
    assert not [u for u, _ in fake_http["post"] if u.endswith("/model")]


def test_upload_clip_patch_and_remove(client, tmp_path, monkeypatch, fake_http):
    monkeypatch.setenv("FISH_AUDIO_API_KEY", "fk")
    h, pid, _ = setup_persona(client, tmp_path)
    r = clone(client, h, pid, files={"file": ("clip.mp3", tone(tmp_path, 25, "clip.mp3"), "audio/mpeg")})
    assert r.status_code == 200 and r.json()["voice"]["source"]["kind"] == "upload"

    # Editing other voice settings can't overwrite or remove the clone.
    client.patch(f"/api/legacy/personas/{pid}", headers=h, json={"voice_config": {"clone": {"reference_id": "evil"}, "rate": 1}})
    from legacy import db
    cfg = json.loads(db.one("SELECT voice_config FROM personas WHERE id = ?", (pid,))["voice_config"])
    assert cfg["clone"]["reference_id"] == "fish-model-1" and cfg["rate"] == 1
    sample = tmp_path / "storage" / cfg["clone"]["sample_key"]
    assert sample.exists()

    r = client.delete(f"/api/legacy/personas/{pid}/voice", headers=h)
    assert r.status_code == 200 and r.json()["voice_provider"] == "browser" and r.json()["voice"] is None
    assert fake_http["delete"] == ["https://api.fish.audio/model/fish-model-1"]
    assert not sample.exists()
    assert client.post(f"/api/legacy/personas/{pid}/speak", headers=h, json={"text": "hi"}).status_code == 400


def test_inworld_provider(client, tmp_path, monkeypatch, fake_http):
    monkeypatch.setenv("FISH_AUDIO_API_KEY", "")
    monkeypatch.setenv("INWORLD_API_KEY", "ik")
    h, pid, rid = setup_persona(client, tmp_path)
    r = clone(client, h, pid, recording_id=rid)
    assert r.status_code == 200 and r.json()["voice_provider"] == "inworld"
    s = client.post(f"/api/legacy/personas/{pid}/speak", headers=h, json={"text": "Hello."})
    assert s.status_code == 200 and s.content == b"ID3-inworld"
    _, kw = fake_http["post"][-1]
    assert kw["json"]["voiceId"] == "ws__granddad" and kw["headers"]["Authorization"] == "Basic ik"


def test_deleting_persona_removes_the_remote_voice(client, tmp_path, monkeypatch, fake_http):
    monkeypatch.setenv("FISH_AUDIO_API_KEY", "fk")
    h, pid, rid = setup_persona(client, tmp_path)
    assert clone(client, h, pid, recording_id=rid).status_code == 200
    assert client.delete(f"/api/legacy/personas/{pid}", headers=h).status_code == 200
    assert fake_http["delete"] == ["https://api.fish.audio/model/fish-model-1"]
