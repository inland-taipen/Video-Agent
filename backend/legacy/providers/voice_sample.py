"""Prepare a clean voice sample (for voice cloning) from an uploaded recording.

Cloning services want a short, clean clip of ONE speaker: we cut a window out of
the original recording, convert it to mono 24 kHz WAV, trim long silences and
even out loudness. The original recording is never modified.
"""
from __future__ import annotations

import shutil
import subprocess
import tempfile
from pathlib import Path

MIN_SECONDS = 8.0
DEFAULT_SECONDS = 30.0
MAX_SECONDS = 60.0


class SampleError(ValueError):
    """The recording can't be turned into a usable voice sample (message is user-facing)."""


def _ffmpeg() -> str:
    exe = shutil.which("ffmpeg")
    if not exe:
        raise SampleError("FFmpeg is not installed on the server, so voice samples can't be prepared.")
    return exe


def probe_seconds(path: Path) -> float:
    exe = shutil.which("ffprobe")
    if not exe:
        return 0.0
    try:
        out = subprocess.run([exe, "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
                             capture_output=True, text=True, timeout=30)
        return float(out.stdout.strip() or 0)
    except (ValueError, subprocess.SubprocessError):
        return 0.0


def make_sample(src: Path, start: float = 0.0, seconds: float = DEFAULT_SECONDS) -> bytes:
    """Return WAV bytes: `seconds` of audio starting at `start`, cleaned up for cloning."""
    seconds = max(MIN_SECONDS, min(float(seconds or DEFAULT_SECONDS), MAX_SECONDS))
    start = max(0.0, float(start or 0))
    total = probe_seconds(src)
    if total and total < MIN_SECONDS:
        raise SampleError(f"This recording is only {total:.0f} seconds long. Voice cloning needs at least "
                          f"{MIN_SECONDS:.0f} seconds of them speaking.")
    if total and start >= total - MIN_SECONDS:
        start = max(0.0, total - seconds)
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "sample.wav"
        cmd = [
            _ffmpeg(), "-hide_banner", "-loglevel", "error", "-y",
            "-ss", f"{start:.2f}", "-i", str(src), "-t", f"{seconds:.2f}",
            "-vn", "-ac", "1", "-ar", "24000",
            # drop long pauses (keeps natural short ones), cut rumble, even out loudness
            "-af", "highpass=f=70,silenceremove=stop_periods=-1:stop_duration=0.6:stop_threshold=-45dB,loudnorm=I=-18:TP=-2",
            "-c:a", "pcm_s16le", str(out),
        ]
        try:
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
        except subprocess.TimeoutExpired:
            raise SampleError("Preparing the voice sample took too long. Try a shorter recording.")
        if proc.returncode != 0 or not out.exists():
            raise SampleError("Couldn't read the audio in this recording. Try another file (MP3, WAV, M4A).")
        got = probe_seconds(out)
        if got and got < MIN_SECONDS * 0.75:
            raise SampleError("There isn't enough speech in that part of the recording. "
                              "Pick a recording (or start time) where they talk continuously.")
        return out.read_bytes()
