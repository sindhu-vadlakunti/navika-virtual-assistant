"""
Offline Speech-to-Text Module
-----------------------------
Transcribes audio directly in-process with a cached faster-whisper model.
No HTTP service or internet connection is used. Whisper auto-detects Hindi,
English, and mixed Hindi-English speech, while a domain correction pass
fixes common radar acronyms that Whisper often mishears.
"""

import json
import logging
import os
import re
import threading
from storage_resolver import path as storage_path
from pathlib import Path

import settings_store

log = logging.getLogger("stt")

# ==================== CONFIG ====================
# STT_MODEL/DEVICE/COMPUTE_TYPE are superadmin-tunable (settings_store keys
# "stt_model"/"stt_device"/"stt_compute_type"), but the model below is only
# loaded once at import (see WhisperModel(...) further down), so a change
# needs a manual restart to take effect -- an env var, if explicitly set,
# still wins over the stored setting for deployment-time overrides.
_PROJECT_ROOT = Path(__file__).resolve().parent.parent
# Trelis/whisper-hinglish-preview (Whisper-large-v3 fine-tuned for Hindi-English
# code-switching), converted to CTranslate2 -- replaces stock faster-whisper-small,
# which could not transcribe this app's actual Hinglish speech at all (tested:
# it turned "FSU antenna kharab ho gaya hai" into unrelated word salad). See
# docs/ARCHITECTURE.md for the conversion steps if this model dir needs rebuilding.
# The stored setting (and the documented STT_MODEL override) is project-root
# relative so the folder stays portable across machines; both are resolved to
# an absolute path here, since faster-whisper would otherwise resolve them
# against the working directory of whoever launched the server.
STT_MODEL = settings_store.absolute_path(os.getenv("STT_MODEL")) or settings_store.get_path("stt_model")
STT_DEVICE = os.getenv("STT_DEVICE") or settings_store.get("stt_device")
STT_COMPUTE_TYPE = os.getenv("STT_COMPUTE_TYPE") or settings_store.get("stt_compute_type")
FAULT_DATA_FILE = storage_path('faults')
# ==================================================

# Enforce offline behavior even when this module is run directly instead of
# being imported through rag_server.py. WhisperModel also receives
# local_files_only=True below, so no missing model can trigger a download.
os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["TRANSFORMERS_OFFLINE"] = "1"
os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"

_local_model = None
_local_model_load_lock = threading.Lock()
_local_transcription_lock = threading.Lock()


def _build_domain_prompt():
    """Builds a Whisper prompt from the acronyms/jargon used across
    fault_data.json (FSU, RFOU, BITE, subsystem names, etc). Whisper biases
    its recognition toward words seen in the prompt, which meaningfully
    improves accuracy on domain jargon it wouldn't otherwise recognize.
    Rebuilt from fault_data.json directly so it stays current as faults are
    added/edited, instead of a hardcoded list going stale."""
    try:
        with open(FAULT_DATA_FILE, "r", encoding="utf-8-sig") as f:
            faults = json.load(f)
    except (OSError, json.JSONDecodeError) as e:
        log.warning(f"Could not load {FAULT_DATA_FILE.name} for STT domain prompt: {e}")
        return ""

    acronyms = set()
    for fault in faults:
        for field in ("fault_name", "subsystem", "subsystem_full", "related_alarm"):
            value = fault.get(field)
            if value:
                acronyms.update(re.findall(r"\b[A-Z]{2,6}\b", value))

    if not acronyms:
        return ""

    return "Radar maintenance terminology: " + ", ".join(sorted(acronyms)) + "."


DOMAIN_PROMPT = _build_domain_prompt()

# The Trelis Hinglish fine-tune (default STT_MODEL above) enters a degenerate
# repetition-loop hallucination when given ANY prompt-style conditioning --
# tested: the raw acronym list above, a natural-sentence rephrasing, the
# `hotwords` param instead of `initial_prompt`, even combined with
# repetition_penalty/no_repeat_ngram_size safety nets. Every variant produced
# garbage (one hallucinated unrelated German words) while the *same* audio
# transcribes correctly with no prompt at all. So prompt-based acronym
# biasing is off by default for this model; DOMAIN_TRANSCRIPT_FIXES below
# (regex cleanup after transcription) is the fallback for acronym accuracy
# instead. Re-enable only if STT_MODEL is pointed back at a stock Whisper
# checkpoint that doesn't have this failure mode.
def _stt_use_domain_prompt():
    env = os.getenv("STT_USE_DOMAIN_PROMPT")
    if env is not None:
        return env == "1"
    return bool(settings_store.get("stt_use_domain_prompt"))

DOMAIN_TRANSCRIPT_FIXES = [
    # "FSU" mis-heard as "if issue" by the Trelis Hinglish model specifically
    # (observed directly in testing); safe to correct since "if issue" alone
    # (not "if the issue"/"if an issue") is not a natural English phrase.
    (re.compile(r"\bif\s+issue\b", re.IGNORECASE), "FSU"),
    (re.compile(r"\bif\s+(?:that'?s|thats|i see)\s+you\b", re.IGNORECASE), "FSU"),
    (re.compile(r"\b(?:and\s+)?as\s+you\b", re.IGNORECASE), "FSU"),
    (re.compile(r"\bf\s*\.\s*s\s*\.\s*u\s*\.?\s*(?:g\s*\.\s*r\s*\.?)?", re.IGNORECASE), "FSU"),
    (re.compile(r"\bglobal\s+(?:view|fail you|fail your|value)\b", re.IGNORECASE), "global failure"),
    (re.compile(r"\bf\s*s\s*u\b", re.IGNORECASE), "FSU"),
    (re.compile(r"\br\s*f\s*o\s*u\b", re.IGNORECASE), "RFOU"),
    (re.compile(r"\bp\s*c\s*r\b", re.IGNORECASE), "PCR"),
    (re.compile(r"\ba\s*d\s*p\s*g\b", re.IGNORECASE), "ADPG"),
    (re.compile(r"\bd\s*r\s*c\s*u\b", re.IGNORECASE), "DRCU"),
    (re.compile(r"पी\s*सी\s*आर"), "PCR"),
    (re.compile(r"सी\s*पी\s*आर"), "CPR"),
]

# Well-known Whisper hallucinations produced from silence, background noise,
# or very weak speech. These must never become RAG queries.
HALLUCINATION_RE = re.compile(
    r"(?:amara\.org|sous[- ]titres|subtitles? (?:by|made|created)|"
    r"thank you (?:all )?for (?:your time|watching)|thanks for watching|"
    r"we(?:'|’)ll see you in the next video|please subscribe)",
    re.IGNORECASE,
)


def _normalize_domain_transcript(text):
    cleaned = text.strip()
    for pattern, replacement in DOMAIN_TRANSCRIPT_FIXES:
        cleaned = pattern.sub(replacement, cleaned)
    return re.sub(r"\s+", " ", cleaned).strip()


def _normalized_audio_for_retry(audio_path):
    """Decode and amplify quiet audio for the second Whisper pass."""
    import numpy as np
    from faster_whisper.audio import decode_audio

    audio = decode_audio(str(audio_path), sampling_rate=16000)
    if audio.size == 0:
        log.warning("Uploaded audio decoded to zero samples.")
        return audio

    peak = float(np.max(np.abs(audio)))
    rms = float(np.sqrt(np.mean(np.square(audio, dtype=np.float64))))
    log.info("Captured audio level before normalization: RMS=%.6f, peak=%.6f", rms, peak)

    if peak > 0:
        gain = min(max(0.80 / peak, 1.0), 30.0)
        if gain > 1.01:
            audio = np.clip(audio * gain, -1.0, 1.0).astype(np.float32)
            log.info("Applying %.1fx gain for no-VAD Whisper retry.", gain)
    return audio


def _is_suspicious_transcript(text, info=None):
    """Identify empty/stock hallucinations and unreliable foreign decoding."""
    if not text or not text.strip():
        return True
    if HALLUCINATION_RE.search(text):
        return True
    language = getattr(info, "language", "")
    probability = float(getattr(info, "language_probability", 0.0) or 0.0)
    if language not in {"en", "hi"} and probability < 0.60:
        return True
    return False


def _get_local_model():
    """Load the cached offline model only when an audio request needs it."""
    global _local_model
    if _local_model is not None:
        return _local_model

    with _local_model_load_lock:
        if _local_model is not None:
            return _local_model

        try:
            from faster_whisper import WhisperModel
        except ImportError as e:
            raise RuntimeError(
                "Offline STT requires faster-whisper. Run: pip install faster-whisper"
            ) from e

        log.info(
            "Loading offline Whisper model '%s' on %s (%s)...",
            STT_MODEL,
            STT_DEVICE,
            STT_COMPUTE_TYPE,
        )
        try:
            _local_model = WhisperModel(
                STT_MODEL,
                device=STT_DEVICE,
                compute_type=STT_COMPUTE_TYPE,
                local_files_only=True,
            )
        except Exception as e:
            raise RuntimeError(
                f"Could not load cached offline Whisper model '{STT_MODEL}' on "
                f"{STT_DEVICE}. Ensure the model already exists locally or configure "
                "STT_MODEL/STT_DEVICE/STT_COMPUTE_TYPE. Network downloads are disabled."
            ) from e
        log.info("Offline Whisper model loaded.")
        return _local_model


def _transcribe_locally(audio_path):
    """Transcribe with the cached in-process Whisper model."""
    model = _get_local_model()
    use_domain_prompt = _stt_use_domain_prompt()
    kwargs = {
        "beam_size": 5,
        "vad_filter": True,
        "condition_on_previous_text": False,
    }
    if DOMAIN_PROMPT and use_domain_prompt:
        kwargs["initial_prompt"] = DOMAIN_PROMPT

    # CTranslate2 model instances are not guaranteed to be safe for concurrent
    # calls from multiple FastAPI worker threads.
    with _local_transcription_lock:
        segments, info = model.transcribe(str(audio_path), **kwargs)
        raw_text = " ".join(segment.text.strip() for segment in segments).strip()
        if _is_suspicious_transcript(raw_text, info):
            # Browser microphones can produce quiet but valid recordings, and
            # Whisper can turn weak audio into stock subtitle/video phrases.
            # Normalize it and retry with explicit expected languages.
            log.warning(
                "Rejected unreliable Whisper transcript %r; retrying normalized audio "
                "with explicit English/Hindi decoding.",
                raw_text,
            )
            retry_audio = _normalized_audio_for_retry(audio_path)
            recovered_text = ""
            recovered_info = info
            for forced_language in ("en", "hi"):
                retry_kwargs = dict(kwargs)
                retry_kwargs.update({
                    "vad_filter": False,
                    "language": forced_language,
                })
                if use_domain_prompt:
                    retry_kwargs["initial_prompt"] = (
                        "3D ASR radar maintenance question. Technical terms include "
                        "PCR, CPR, TCU, AAG, UPS, PAU, GCBU, FSU and BITE."
                    )
                segments, candidate_info = model.transcribe(retry_audio, **retry_kwargs)
                candidate = " ".join(
                    segment.text.strip() for segment in segments
                ).strip()
                if not _is_suspicious_transcript(candidate, candidate_info):
                    recovered_text = candidate
                    recovered_info = candidate_info
                    break
                log.warning(
                    "Rejected %s recovery transcript %r.", forced_language, candidate
                )
            raw_text, info = recovered_text, recovered_info
    log.info(
        "Local Whisper detected language '%s' with probability %.2f",
        getattr(info, "language", "unknown"),
        getattr(info, "language_probability", 0.0),
    )
    return raw_text


def transcribe_audio(audio_path):
    """Return a transcript using only the offline in-process model."""
    path = Path(audio_path)
    if not path.exists():
        raise FileNotFoundError(f"Audio file not found: {path}")

    raw_text = _transcribe_locally(path)
    text = _normalize_domain_transcript(raw_text)
    log.info("Transcribed: %s", raw_text)
    if text != raw_text:
        log.info(f"Domain-normalized transcript: {text}")
    return text


def _interactive_test():
    import sys
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")

    if len(sys.argv) < 2:
        print("Usage: python stt_module.py <path_to_audio_file.wav>")
        return

    audio_path = sys.argv[1]
    text = transcribe_audio(audio_path)
    print(f"\nTranscribed text:\n{text}\n")


if __name__ == "__main__":
    _interactive_test()
