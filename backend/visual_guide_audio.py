"""Read-only access to pre-generated Visual Guide step audio."""

from __future__ import annotations

import base64
import hashlib
import json
from storage_resolver import path as storage_path
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parent.parent
MANIFEST_FILE = storage_path('audio_manifest')


def instruction_sha256(instruction):
    return hashlib.sha256((instruction or "").strip().encode("utf-8")).hexdigest()


def voice_fingerprint(language):
    from tts_module import _backend_id, TTS_NORMALIZATION_VERSION
    return TTS_NORMALIZATION_VERSION + ":" + _backend_id(language)


def manifest_key(fault_id, step_number, language="en"):
    return f"{(fault_id or '').strip()}:{int(step_number)}:{(language or 'en').strip().lower()}"


def _load_manifest():
    try:
        data = json.loads(MANIFEST_FILE.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {"entries": {}}
    if not isinstance(data, dict) or not isinstance(data.get("entries"), dict):
        return {"entries": {}}
    return data


def _safe_audio_path(relative_path):
    if not relative_path:
        return None
    try:
        import storage_resolver as storage
        if storage.state()['mode'] == 'managed':
            prefix = 'media/tts_cache/'
            if not str(relative_path).startswith(prefix):
                return None
            return storage.child(storage.resolve('tts_cache'), str(relative_path)[len(prefix):])
        candidate = (PROJECT_ROOT / relative_path).resolve()
        cache_root = (PROJECT_ROOT / "media" / "tts_cache").resolve()
        candidate.relative_to(cache_root)
    except (OSError, ValueError):
        return None
    return candidate


def get_step_audio_payload(fault_id, step_number, instruction, language="en"):
    """Return a wire-ready cached audio payload without synthesizing at runtime."""
    normalized_language = (language or "en").strip().lower()
    cache_language = "hi" if normalized_language in {"hi", "hinglish"} else "en"
    audio_id = manifest_key(fault_id, step_number, cache_language)
    unavailable = {
        "audio_id": audio_id,
        "audio_available": False,
        "audio_format": "mp3",
        "audio_mime_type": "audio/mpeg",
        "audio_encoding": "base64",
        "audio_base64": "",
    }
    if normalized_language not in {"en", "hi", "hinglish"}:
        return unavailable

    entry = _load_manifest().get("entries", {}).get(audio_id)
    if not isinstance(entry, dict):
        return unavailable
    if entry.get("instruction_sha256") != instruction_sha256(instruction):
        return unavailable
    if entry.get("tts_voice") != voice_fingerprint(cache_language):
        return unavailable

    audio_path = _safe_audio_path(entry.get("audio_file"))
    try:
        if audio_path is None or not audio_path.is_file() or audio_path.stat().st_size <= 0:
            return unavailable
        encoded = base64.b64encode(audio_path.read_bytes()).decode("ascii")
    except OSError:
        return unavailable

    return {
        **unavailable,
        "audio_available": True,
        "audio_base64": encoded,
    }
