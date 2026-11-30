"""Local Maya speech for NAVIKA, encoded as MP3 for web and Unity clients.

The installed Maya Linux service supplies English, Hindi and Hinglish using
Nivedita. Displayed answers are never modified. Legacy model helpers remain
available for maintenance but are not loaded or used by production routes.
"""

import base64
import hashlib
import json
import logging
import re
import tempfile
import threading
from storage_resolver import path as storage_path
from pathlib import Path

import lameenc
import numpy as np

from indic_transliteration import sanscript
from indic_transliteration.sanscript import transliterate
from hindi_transliteration import transliterate_for_speech_fast
from runtime_config import DESCRIPTION_TOKENIZER_MODEL, INDIC_PARLER_MODEL
import settings_store
import maya_tts
import maya3_tts


log = logging.getLogger("tts")

_PROJECT_ROOT = Path(__file__).resolve().parent.parent
CACHE_DIR = storage_path('tts_cache')
KOKORO_MODEL = _PROJECT_ROOT / "media" / "kokoro_model" / "kokoro-v1.0.onnx"
KOKORO_VOICES = _PROJECT_ROOT / "media" / "kokoro_model" / "voices-v1.0.bin"
HINGLISH_OVERRIDES = storage_path('pronunciation')
FAULT_DATA_PATH = storage_path('faults')
INDIC_PARLER_DEVICE = "cuda:0"
RANI_DESCRIPTION = (
    "Rani speaks clearly at a natural, moderate pace, in a warm, friendly, "
    "natural conversational tone. Her Hindi pronunciation is clear and "
    "expressive. The recording is very clear with no background noise."
)

ENGLISH_VOICE = "hf_alpha"
HINGLISH_VOICE = "hf_beta"
ENGLISH_SPEED = 1.0
HINGLISH_SPEED = 0.97
ENGLISH_PAUSE_MS = 180
HINGLISH_PAUSE_MS = 350
DEFAULT_LANGUAGE = "en"
MP3_BITRATE_KBPS = 96
TTS_NORMALIZATION_VERSION = "maya3-native-nivedita-v1"

_kokoro = None
_kokoro_load_lock = threading.Lock()
_synthesis_lock = threading.Lock()
_override_lookup = None
_rani_model = None
_rani_tokenizer = None
_rani_description_inputs = None
_rani_load_lock = threading.Lock()


def _get_kokoro():
    global _kokoro
    if _kokoro is not None:
        return _kokoro
    with _kokoro_load_lock:
        if _kokoro is None:
            if not KOKORO_MODEL.exists() or not KOKORO_VOICES.exists():
                raise RuntimeError(
                    "Kokoro model files are missing. Expected "
                    f"{KOKORO_MODEL} and {KOKORO_VOICES}."
                )
            from kokoro_onnx import Kokoro

            log.info("Loading offline Kokoro TTS model...")
            _kokoro = Kokoro(str(KOKORO_MODEL), str(KOKORO_VOICES))
            log.info(
                "Kokoro TTS ready (English=%s, Hinglish=%s).",
                settings_store.get("tts_english_voice"), settings_store.get("tts_hinglish_voice"),
            )
    return _kokoro


def warm_up_hindi_tts():
    """Start or reuse Maya 3 before accepting speech requests."""
    maya3_tts.ensure_ready()


def _get_rani():
    global _rani_model, _rani_tokenizer, _rani_description_inputs
    if _rani_model is not None:
        return _rani_model, _rani_tokenizer, _rani_description_inputs
    with _rani_load_lock:
        if _rani_model is not None:
            return _rani_model, _rani_tokenizer, _rani_description_inputs

        import torch
        from parler_tts import ParlerTTSForConditionalGeneration
        from transformers import AutoTokenizer

        if not torch.cuda.is_available():
            raise RuntimeError("Indic Parler Rani requires a CUDA GPU.")
        log.info("Loading Indic Parler Rani on %s...", INDIC_PARLER_DEVICE)
        model = ParlerTTSForConditionalGeneration.from_pretrained(
            INDIC_PARLER_MODEL,
            local_files_only=True,
            torch_dtype=torch.bfloat16,
            attn_implementation={
                "text_encoder": "eager",
                "audio_encoder": "eager",
                "decoder": "sdpa",
            },
        ).to(INDIC_PARLER_DEVICE)
        model.eval()
        tokenizer = AutoTokenizer.from_pretrained(
            INDIC_PARLER_MODEL,
            local_files_only=True,
        )
        description_tokenizer = AutoTokenizer.from_pretrained(
            DESCRIPTION_TOKENIZER_MODEL,
            local_files_only=True,
        )
        description = description_tokenizer(
            RANI_DESCRIPTION,
            return_tensors="pt",
        ).to(INDIC_PARLER_DEVICE)
        _rani_model = model
        _rani_tokenizer = tokenizer
        _rani_description_inputs = description
        log.info("Indic Parler Rani is ready.")
        return _rani_model, _rani_tokenizer, _rani_description_inputs


def _strip_markdown_for_speech(text):
    """Remove visual formatting so it is not pronounced."""
    text = re.sub(r"---STEP_END---", "", text)
    text = re.sub(
        r"^\s*\[VISUAL_SEARCH_TERMS\]:.*$",
        "",
        text,
        flags=re.IGNORECASE | re.MULTILINE,
    )
    text = re.sub(r"!\[([^\]]*)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"^\s*#{1,6}\s*", "", text, flags=re.MULTILINE)
    text = re.sub(r"^\s*>\s?", "", text, flags=re.MULTILINE)
    text = re.sub(r"^\s*(?:[-+*•])\s+", "", text, flags=re.MULTILINE)
    text = re.sub(r"^\s*\d+[.)]\s+", "", text, flags=re.MULTILINE)
    text = re.sub(r"^\s*(?:-{3,}|\*{3,}|_{3,})\s*$", "", text, flags=re.MULTILINE)
    text = re.sub(r"\*+|__|~~|`+", "", text)
    text = re.sub(r"[⚠️🔧🔩📋🔍⬡✅⚙️🌐⏹🔁▸▶•]", "", text)
    return re.sub(r"\s+", " ", text).strip()


_SMALL_NUMBER_WORDS = (
    "zero", "one", "two", "three", "four", "five", "six", "seven", "eight",
    "nine", "ten", "eleven", "twelve", "thirteen", "fourteen", "fifteen",
    "sixteen", "seventeen", "eighteen", "nineteen",
)
_TENS_WORDS = (
    "", "", "twenty", "thirty", "forty", "fifty", "sixty", "seventy",
    "eighty", "ninety",
)


def _integer_to_english(value):
    number = int(value)
    if number < 20:
        return _SMALL_NUMBER_WORDS[number]
    if number < 100:
        tens, remainder = divmod(number, 10)
        return _TENS_WORDS[tens] + (
            f"-{_SMALL_NUMBER_WORDS[remainder]}" if remainder else ""
        )
    if number < 1000:
        hundreds, remainder = divmod(number, 100)
        suffix = f" {_integer_to_english(remainder)}" if remainder else ""
        return f"{_SMALL_NUMBER_WORDS[hundreds]} hundred{suffix}"
    if number < 10000:
        thousands, remainder = divmod(number, 1000)
        suffix = f" {_integer_to_english(remainder)}" if remainder else ""
        return f"{_integer_to_english(thousands)} thousand{suffix}"
    return str(number)


def _normalize_english_for_speech(text):
    """Make English procedures and acronyms sound natural."""
    text = re.sub(r"\bSTEP\b", "Step", text, flags=re.IGNORECASE)
    text = re.sub(r"\bACTION\b", "Action", text, flags=re.IGNORECASE)
    text = re.sub(r"\bSAFETY WARNINGS\b", "Safety warnings", text, flags=re.IGNORECASE)
    text = re.sub(r"\bTOOLS REQUIRED\b", "Tools required", text, flags=re.IGNORECASE)
    text = re.sub(r"\b3D\b", "three D", text, flags=re.IGNORECASE)
    text = re.sub(
        r"\b([A-Z]{2,6})\s*/\s*([A-Z]{2,6})\b",
        r"\1 or \2",
        text,
    )
    text = re.sub(
        r"\b(RADAR|BITE)\b",
        lambda match: match.group(1).lower(),
        text,
    )
    text = re.sub(
        r"\b([A-Z]{2,6})\b",
        lambda match: " ".join(match.group(1)),
        text,
    )
    text = re.sub(r"\bre[\s-]*insert\b", "insert again", text, flags=re.IGNORECASE)
    text = re.sub(
        r"\bsub[\s-]*components\b",
        "smaller components",
        text,
        flags=re.IGNORECASE,
    )
    text = re.sub(
        r"(?<![\w.])(\d{1,3}(?:,\d{3})+)(?!\w|\.\d)",
        lambda match: _integer_to_english(match.group(1).replace(",", "")),
        text,
    )
    return re.sub(
        r"(?<![\w.])(\d{1,4})(?!\w|\.\d)",
        lambda match: _integer_to_english(match.group(1)),
        text,
    )


_HINGLISH_NUMBER_WORDS = {
    "0": "shunya", "1": "ek", "2": "do", "3": "teen", "4": "chaar",
    "5": "paanch", "6": "chhah", "7": "saat", "8": "aath", "9": "nau",
    "10": "das", "11": "gyaarah", "12": "baarah",
}


def _prepare_hinglish_for_speech(text):
    """Create one continuous Roman Hinglish instruction for Kokoro."""
    if re.search(r"[ऀ-ॿ]", text):
        text = transliterate(text, sanscript.DEVANAGARI, sanscript.ITRANS)
    text = re.sub(
        r"\bSTEP\s*(\d{1,2})\b",
        lambda match: f"Step {_HINGLISH_NUMBER_WORDS.get(match.group(1), match.group(1))}",
        text,
        flags=re.IGNORECASE,
    )
    text = re.sub(
        r"\b([A-Z]{2,6})\s*/\s*([A-Z]{2,6})\b",
        r"\1 ya \2",
        text,
    )
    return re.sub(r"\s+", " ", text).strip()


def _normalized_key(text):
    return re.sub(r"\s+", " ", text).strip()


def _load_override_lookup():
    global _override_lookup
    if _override_lookup is not None:
        return _override_lookup
    lookup = {}
    try:
        overrides = json.loads(HINGLISH_OVERRIDES.read_text(encoding="utf-8"))
        faults = json.loads(FAULT_DATA_PATH.read_text(encoding="utf-8"))
        faults_by_id = {fault.get("fault_id"): fault for fault in faults}
        for fault_id, config in overrides.items():
            fault = faults_by_id.get(fault_id)
            answer = (fault or {}).get("fixed_answer_hi")
            if answer and isinstance(config, dict) and config.get("segments"):
                lookup[_normalized_key(answer)] = config
    except Exception as exc:
        log.warning("Could not load Hinglish pronunciation overrides: %s", exc)
    _override_lookup = lookup
    return lookup


def _split_for_indic_parler(text, max_chars=90):
    """Backward-compatible name for the word-safe sentence chunker."""
    sentences = re.split(r"(?<=[.!?।])\s+", text)
    chunks, current = [], ""

    def flush():
        nonlocal current
        if current:
            chunks.append(current)
            current = ""

    for sentence in sentences:
        for word in sentence.strip().split():
            candidate = f"{current} {word}".strip()
            if current and len(candidate) > max_chars:
                flush()
                current = word
            else:
                current = candidate
        if current and re.search(r"[.!?।]$", sentence.strip()):
            flush()
    flush()
    return chunks or [text]


def _strip_espeak_language_markers(phonemes):
    """Remove switch labels that Kokoro otherwise pronounces as 'en'/'hi'."""
    return re.sub(r"\((?:en|hi|en-us|en-gb)\)", "", phonemes).strip()


def _speech_plan(text, language):
    # English/Hinglish Kokoro voice ids are superadmin-tunable (settings_store
    # keys "tts_english_voice"/"tts_hinglish_voice"); read live so a change
    # applies immediately -- it also naturally busts the TTS cache for that
    # language, since the voice id feeds the cache key (see cache_key below).
    cleaned = _strip_markdown_for_speech(text)
    if language == "en":
        spoken = _normalize_english_for_speech(cleaned)
        return {
            "segments": _split_for_indic_parler(spoken, max_chars=150),
            "voice": settings_store.get("tts_english_voice"),
            "lang": "en-us",
            "speed": ENGLISH_SPEED,
            "pause_ms": ENGLISH_PAUSE_MS,
        }
    if language in {"hi", "hinglish"}:
        hinglish_voice = settings_store.get("tts_hinglish_voice")
        override = _load_override_lookup().get(_normalized_key(cleaned))
        if override:
            return {
                "segments": override["segments"],
                "voice": hinglish_voice,
                "lang": "hi",
                "speed": float(override.get("speed", HINGLISH_SPEED)),
                "pause_ms": int(override.get("pause_ms", HINGLISH_PAUSE_MS)),
            }
        spoken = _prepare_hinglish_for_speech(cleaned)
        return {
            "segments": _split_for_indic_parler(spoken, max_chars=120),
            "voice": hinglish_voice,
            "lang": "hi",
            "speed": HINGLISH_SPEED,
            "pause_ms": HINGLISH_PAUSE_MS,
        }
    raise ValueError(f"Unsupported TTS language: {language}")


def _pcm_to_mp3_bytes(audio, sample_rate):
    pcm = (np.clip(audio, -1.0, 1.0) * 32767.0).astype("<i2").tobytes()
    encoder = lameenc.Encoder()
    encoder.set_bit_rate(MP3_BITRATE_KBPS)
    encoder.set_in_sample_rate(int(sample_rate))
    encoder.set_channels(1)
    encoder.set_quality(2)
    return encoder.encode(pcm) + encoder.flush()


def _synthesize_rani_to_mp3_bytes(text, on_chunk=None):
    """Generate natural Hinglish with Rani and stream sentence chunks."""
    import torch

    model, tokenizer, description = _get_rani()
    speech_text = transliterate_for_speech_fast(_strip_markdown_for_speech(text))
    chunks = _split_for_indic_parler(speech_text, max_chars=90)
    waveforms = []
    sample_rate = int(model.config.audio_encoder.sampling_rate)

    with _synthesis_lock, torch.inference_mode():
        for chunk_index, chunk in enumerate(chunks):
            prompt = tokenizer(chunk, return_tensors="pt").to(INDIC_PARLER_DEVICE)
            max_audio_tokens = max(384, min(1800, len(chunk) * 10 + 250))
            generated = model.generate(
                input_ids=description.input_ids,
                attention_mask=description.attention_mask,
                prompt_input_ids=prompt.input_ids,
                prompt_attention_mask=prompt.attention_mask,
                decoder_attention_mask=torch.ones(
                    (prompt.input_ids.shape[0], 1),
                    dtype=torch.long,
                    device=INDIC_PARLER_DEVICE,
                ),
                do_sample=True,
                max_new_tokens=max_audio_tokens,
            )
            waveform = generated.detach().float().cpu().numpy().reshape(-1)
            waveforms.append(waveform)
            if on_chunk is not None:
                on_chunk(_pcm_to_mp3_bytes(waveform, sample_rate), chunk_index)

    if not waveforms:
        raise RuntimeError("Rani produced no audio.")
    silence = np.zeros(int(sample_rate * 0.12), dtype=np.float32)
    combined = []
    for index, waveform in enumerate(waveforms):
        if index:
            combined.append(silence)
        combined.append(waveform)
    return _pcm_to_mp3_bytes(np.concatenate(combined), sample_rate)


def _synthesize_kokoro_to_mp3_bytes(text, language, on_chunk=None):
    plan = _speech_plan(text, language)
    model = _get_kokoro()
    waveforms = []
    sample_rate = None
    with _synthesis_lock:
        for index, segment in enumerate(plan["segments"]):
            if plan["lang"] == "hi":
                phonemes = model.tokenizer.phonemize(segment, "hi")
                phonemes = _strip_espeak_language_markers(phonemes)
                audio, sample_rate = model.create(
                    phonemes,
                    voice=plan["voice"],
                    speed=plan["speed"],
                    is_phonemes=True,
                )
            else:
                audio, sample_rate = model.create(
                    segment,
                    voice=plan["voice"],
                    speed=plan["speed"],
                    lang=plan["lang"],
                )
            audio = np.asarray(audio, dtype=np.float32).reshape(-1)
            fade_samples = min(int(sample_rate * 0.008), len(audio) // 2)
            if fade_samples:
                fade = np.linspace(0.0, 1.0, fade_samples, dtype=np.float32)
                audio[:fade_samples] *= fade
                audio[-fade_samples:] *= fade[::-1]
            trailing_silence = np.zeros(
                int(sample_rate * plan["pause_ms"] / 1000),
                dtype=np.float32,
            )
            chunk_audio = np.concatenate((audio, trailing_silence))
            waveforms.append(chunk_audio)
            if on_chunk is not None:
                on_chunk(_pcm_to_mp3_bytes(chunk_audio, sample_rate), index)
    if not waveforms or sample_rate is None:
        raise RuntimeError("Kokoro produced no audio.")
    return _pcm_to_mp3_bytes(np.concatenate(waveforms), sample_rate)


def _backend_id(language):
    return maya3_tts.backend_id(language)


def _synthesize_maya_to_mp3_bytes(text, language, on_chunk=None):
    spoken = _strip_markdown_for_speech(text)
    if language == "en":
        spoken = _normalize_english_for_speech(spoken)
    # Maya 3 natively handles Hindi and Roman Hinglish.
    return maya3_tts.synthesize(spoken, language, on_chunk=on_chunk)


def _cache_path_for_text(text, backend_id, language):
    cache_language = "hi" if language in {"hi", "hinglish"} else language
    cache_key = hashlib.sha256(
        f"{TTS_NORMALIZATION_VERSION}|{cache_language}|{backend_id}|{text}".encode("utf-8")
    ).hexdigest()
    return CACHE_DIR / f"{cache_key}.mp3"


def get_cached_tts_path(text, language):
    cached_path = _cache_path_for_text(text, _backend_id(language), language)
    if cached_path.exists() and cached_path.stat().st_size > 0:
        return str(cached_path)
    return None


def cached_text_to_speech_base64(text, language):
    path = get_cached_tts_path(text, language)
    if path is None:
        return ""
    return base64.b64encode(Path(path).read_bytes()).decode("ascii")


def text_to_speech(text, output_path=None, language=DEFAULT_LANGUAGE):
    if not text or not text.strip():
        raise ValueError("Cannot synthesize empty text")
    _backend_id(language)
    synthesize = lambda: _synthesize_maya_to_mp3_bytes(text, language)
    if output_path is not None:
        Path(output_path).write_bytes(synthesize())
        return str(output_path)

    CACHE_DIR.mkdir(exist_ok=True)
    cached_path = _cache_path_for_text(text, _backend_id(language), language)
    existing = get_cached_tts_path(text, language)
    if existing is not None:
        log.info("Maya TTS cache hit.")
        return existing

    mp3_bytes = synthesize()
    with tempfile.NamedTemporaryFile(dir=str(CACHE_DIR), prefix="tts_", suffix=".mp3", delete=False) as tmp:
        temp_path = Path(tmp.name)
    try:
        temp_path.write_bytes(mp3_bytes)
        temp_path.replace(cached_path)
    finally:
        if temp_path.exists():
            temp_path.unlink()
    return str(cached_path)


def text_to_speech_stream(text, language, on_chunk):
    if not text or not text.strip():
        raise ValueError("Cannot synthesize empty text")
    CACHE_DIR.mkdir(exist_ok=True)
    cached_path = _cache_path_for_text(text, _backend_id(language), language)
    if cached_path.exists() and cached_path.stat().st_size > 0:
        log.info("Streaming Maya TTS cache hit.")
        on_chunk(cached_path.read_bytes(), 0)
        return str(cached_path)

    mp3_bytes = _synthesize_maya_to_mp3_bytes(text, language, on_chunk=on_chunk)
    with tempfile.NamedTemporaryFile(dir=str(CACHE_DIR), prefix="tts_", suffix=".mp3", delete=False) as tmp:
        temp_path = Path(tmp.name)
    try:
        temp_path.write_bytes(mp3_bytes)
        temp_path.replace(cached_path)
    finally:
        if temp_path.exists():
            temp_path.unlink()
    return str(cached_path)


def text_to_speech_base64(text, language=DEFAULT_LANGUAGE):
    if not text or not text.strip():
        return ""
    try:
        path = text_to_speech(text, language=language)
        return base64.b64encode(Path(path).read_bytes()).decode("utf-8")
    except Exception as exc:
        log.error("Maya TTS failed; returning text-only response: %s", exc)
        return ""
