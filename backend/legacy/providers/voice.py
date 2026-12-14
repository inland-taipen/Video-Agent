"""Voice (text-to-speech) providers for persona replies.

The conversation engine only ever produces text. How that text becomes sound is
decided per persona by `personas.voice_provider`:

  browser     — the frontend speaks with window.speechSynthesis (generic voice).
                The server does nothing; `synthesize` is never called.
  fish        — Fish Audio voice clone (free model `s3-pro-free`, FISH_AUDIO_API_KEY).
  inworld     — Inworld instant voice clone (INWORLD_API_KEY; free plan includes
                a commercial licence and some monthly minutes).
  elevenlabs  — a pre-made ElevenLabs voice_id (LEGACY_ENABLE_ELEVENLABS=1).
                Cloning there needs a paid plan, so it isn't offered in the UI.

A clone is created once from a short, clean sample of the person speaking
(see voice_sample.py) and stored in `personas.voice_config["clone"]`. Every
clone needs a separate `voice_clone` consent record (routes.py).

Adding a provider = subclass VoiceProvider (set can_clone and implement clone/
delete_clone if it clones), then register it in _PROVIDERS.
"""
from __future__ import annotations

import base64
import hashlib
import os
from abc import ABC, abstractmethod
from typing import Optional

import requests

from .. import config
from .http import ProviderError, post


def _key(name: str) -> str:
    return os.getenv(name, "").strip()


class VoiceProvider(ABC):
    name: str
    label: str
    client_side: bool       # True = audio is produced in the browser
    status: str             # working | deferred
    can_clone: bool = False
    free_note: str = ""

    @abstractmethod
    def available(self) -> bool: ...

    def synthesize(self, text: str, voice_config: dict) -> tuple[bytes, str]:
        """Return (audio_bytes, mime_type). Only for server-side providers."""
        raise ProviderError(f"{self.name} synthesises in the browser", retryable=False)

    def clone(self, sample_wav: bytes, title: str, transcript: str = "", language: str = "") -> dict:
        """Create a voice from a WAV sample. Returns provider data kept in voice_config['clone']."""
        raise ProviderError(f"{self.label} can't clone voices", retryable=False)

    def delete_clone(self, clone: dict) -> None:
        """Best effort: remove the voice from the provider's account."""


class BrowserVoice(VoiceProvider):
    name = "browser"
    label = "Browser voice (temporary, not their real voice)"
    client_side = True
    status = "working"

    def available(self) -> bool:
        return True


# ── Fish Audio ───────────────────────────────────────────────────────────────
FISH_API = "https://api.fish.audio"


class FishVoice(VoiceProvider):
    name = "fish"
    label = "Fish Audio voice clone"
    client_side = False
    status = "working"
    can_clone = True
    free_note = "Free model (s3-pro-free) for personal, non-commercial use under fair-use limits."

    def available(self) -> bool:
        return bool(_key("FISH_AUDIO_API_KEY"))

    def _auth(self) -> dict:
        return {"Authorization": f"Bearer {_key('FISH_AUDIO_API_KEY')}"}

    @staticmethod
    def model() -> str:
        return _key("FISH_AUDIO_MODEL") or "s3-pro-free"

    def clone(self, sample_wav: bytes, title: str, transcript: str = "", language: str = "") -> dict:
        data = {"type": "tts", "title": title[:80], "train_mode": "fast", "visibility": "private",
                "enhance_audio_quality": "true"}
        if transcript.strip():
            data["texts"] = transcript.strip()[:4000]
        r = post(f"{FISH_API}/model", headers=self._auth(), data=data,
                 files=[("voices", ("sample.wav", sample_wav, "audio/wav"))], timeout=180)
        try:
            model_id = r.json().get("_id")
        except ValueError:
            model_id = None
        if not model_id:
            raise ProviderError(f"Fish Audio didn't return a voice id: {r.text[:200]}", retryable=False)
        return {"reference_id": model_id}

    def delete_clone(self, clone: dict) -> None:
        if clone.get("reference_id") and self.available():
            try:
                requests.delete(f"{FISH_API}/model/{clone['reference_id']}", headers=self._auth(), timeout=30)
            except requests.RequestException:
                pass

    def _tts(self, body: bytes, content_type: str) -> bytes:
        r = post(f"{FISH_API}/v1/tts", headers={**self._auth(), "model": self.model(), "Content-Type": content_type},
                 data=body, timeout=90, attempts=3)
        if not r.content or r.headers.get("content-type", "").startswith("application/json"):
            raise ProviderError(f"Fish Audio returned no audio: {r.text[:200]}")
        return r.content

    def synthesize(self, text: str, voice_config: dict) -> tuple[bytes, str]:
        import json

        clone = voice_config.get("clone") or {}
        base = {"text": text, "format": "mp3", "mp3_bitrate": 64, "latency": "balanced", "normalize": True}
        if clone.get("reference_id") and not clone.get("zero_shot_only"):
            try:
                return self._tts(json.dumps({**base, "reference_id": clone["reference_id"]}).encode(),
                                 "application/json"), "audio/mpeg"
            except ProviderError as exc:
                # The free model may refuse saved voices — fall through to sending the sample itself.
                if exc.retryable or not clone.get("sample_key"):
                    raise
        if not clone.get("sample_key"):
            raise ProviderError("No voice sample stored for this voice", retryable=False)
        import msgpack

        from ..storage import get_storage
        sample = get_storage().local_path(clone["sample_key"]).read_bytes()
        body = msgpack.packb({**base, "references": [{"audio": sample, "text": clone.get("sample_text", "")}]})
        return self._tts(body, "application/msgpack"), "audio/mpeg"


# ── Inworld ──────────────────────────────────────────────────────────────────
INWORLD_API = "https://api.inworld.ai"


class InworldVoice(VoiceProvider):
    name = "inworld"
    label = "Inworld voice clone"
    client_side = False
    status = "working"
    can_clone = True
    free_note = "Free plan: a few custom voices and limited monthly minutes; commercial use allowed."

    def available(self) -> bool:
        return bool(_key("INWORLD_API_KEY"))

    def _auth(self) -> dict:
        return {"Authorization": f"Basic {_key('INWORLD_API_KEY')}", "Content-Type": "application/json"}

    def clone(self, sample_wav: bytes, title: str, transcript: str = "", language: str = "") -> dict:
        sample = {"audioData": base64.b64encode(sample_wav).decode()}
        if transcript.strip():
            sample["transcription"] = transcript.strip()[:2000]
        body = {"displayName": title[:80], "voiceSamples": [sample],
                "audioProcessingConfig": {"removeBackgroundNoise": True}}
        lang = (language or "").replace("_", "-")
        if lang:
            body["languageCode"] = lang
        r = post(f"{INWORLD_API}/voices/v1/voices:clone", headers=self._auth(), json=body, timeout=180)
        voice_id = ((r.json() or {}).get("voice") or {}).get("voiceId")
        if not voice_id:
            raise ProviderError(f"Inworld didn't return a voice id: {r.text[:200]}", retryable=False)
        return {"voice_id": voice_id}

    def delete_clone(self, clone: dict) -> None:
        if clone.get("voice_id") and self.available():
            try:
                requests.delete(f"{INWORLD_API}/voices/v1/voices/{clone['voice_id']}", headers=self._auth(), timeout=30)
            except requests.RequestException:
                pass

    def synthesize(self, text: str, voice_config: dict) -> tuple[bytes, str]:
        voice_id = (voice_config.get("clone") or {}).get("voice_id")
        if not voice_id:
            raise ProviderError("No Inworld voice configured for this persona", retryable=False)
        r = post(f"{INWORLD_API}/tts/v1/voice", headers=self._auth(), timeout=90, json={
            "text": text[:2000], "voiceId": voice_id, "modelId": _key("INWORLD_TTS_MODEL") or "inworld-tts-2",
            "audioConfig": {"audioEncoding": "MP3", "bitRate": 64000},
        })
        audio = (r.json() or {}).get("audioContent")
        if not audio:
            raise ProviderError(f"Inworld returned no audio: {r.text[:200]}")
        return base64.b64decode(audio), "audio/mpeg"


# ── ElevenLabs (pre-made voice only) ─────────────────────────────────────────
class ElevenLabsVoice(VoiceProvider):
    name = "elevenlabs"
    label = "ElevenLabs voice"
    client_side = False
    status = "deferred"

    def available(self) -> bool:
        return _key("LEGACY_ENABLE_ELEVENLABS") == "1" and bool(_key("ELEVENLABS_API_KEY"))

    def synthesize(self, text: str, voice_config: dict) -> tuple[bytes, str]:
        if not self.available():
            raise ProviderError("ElevenLabs voice is not enabled", retryable=False)
        voice_id: Optional[str] = voice_config.get("elevenlabs_voice_id")
        if not voice_id:
            raise ProviderError("No ElevenLabs voice_id configured for this persona", retryable=False)
        r = post(
            f"https://api.elevenlabs.io/v1/text-to-speech/{voice_id}?output_format=mp3_44100_64",
            headers={"xi-api-key": _key("ELEVENLABS_API_KEY")},
            json={"text": text, "model_id": os.getenv("LEGACY_ELEVENLABS_MODEL", "eleven_flash_v2_5")},
            timeout=60,
        )
        return r.content, "audio/mpeg"


_PROVIDERS = {p.name: p for p in (BrowserVoice(), FishVoice(), InworldVoice(), ElevenLabsVoice())}


def get_voice(name: str) -> VoiceProvider:
    return _PROVIDERS.get(name) or _PROVIDERS["browser"]


def clone_provider(preferred: str = "") -> Optional[VoiceProvider]:
    """The cloning provider to use: the requested one if usable, else the first configured."""
    order = [preferred] if preferred else []
    order += [p.strip() for p in (_key("LEGACY_VOICE_CLONE_ORDER") or "fish,inworld").split(",")]
    for name in order:
        p = _PROVIDERS.get(name)
        if p and p.can_clone and p.available():
            return p
    return None


def catalogue() -> list[dict]:
    return [
        {"name": p.name, "label": p.label, "client_side": p.client_side, "status": p.status,
         "available": p.available(), "can_clone": p.can_clone, "note": p.free_note}
        for p in _PROVIDERS.values()
    ]


# ── Cache: the same sentence in the same voice is synthesised once ───────────
def synthesize_cached(provider: VoiceProvider, text: str, voice_config: dict) -> tuple[bytes, str]:
    clone = voice_config.get("clone") or {}
    ident = clone.get("reference_id") or clone.get("voice_id") or voice_config.get("elevenlabs_voice_id") or ""
    h = hashlib.sha256(f"{provider.name}|{ident}|{clone.get('created_at','')}|{text}".encode()).hexdigest()[:32]
    path = config.cache_root() / "tts" / f"{h}.mp3"
    if path.exists():
        return path.read_bytes(), "audio/mpeg"
    audio, mime = provider.synthesize(text, voice_config)
    if mime == "audio/mpeg" and audio:
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_suffix(".part")
            tmp.write_bytes(audio)
            tmp.replace(path)
        except OSError:
            pass
    return audio, mime
