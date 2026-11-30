"""Central store for Super-Admin-configurable site settings.

This is the single source of truth for every value a superadmin can tune
without editing code: which LLM/Ollama server is used, STT/TTS behavior,
retrieval tuning, session/lockout security, feature on/off switches,
branding, and the announcement banner.

SCHEMA below is deliberately the *only* place a new simple setting needs to
be declared -- both the API (rag_server.py's /superadmin/settings/* routes)
and the superadmin frontend's generic settings form are driven entirely by
this list, so adding one more toggle or text field later is a one-entry
change here, not a new endpoint or new UI code.

Values are persisted to data/site_settings.json, written atomically (temp
file + os.replace) under a module-level lock -- the same tradeoff already
used elsewhere in this codebase (auth.py's users.json, logbook.py) for a
small, infrequently-written JSON file with no concurrent-writer contention
to speak of.

A fresh install has no site_settings.json yet; get_all()/get() transparently
fall back to each field's `default` (which mirrors today's hardcoded
values), so deploying this module changes no behavior until a superadmin
actually edits something.

Path-valued settings (marked `"path": True` in SCHEMA) are always kept
*relative to the project root* -- both the defaults and anything a
superadmin types in -- so the whole project folder stays copy-paste
portable to another machine or another folder name. get_path() turns one
back into an absolute path at use time, and a stale absolute path left in
site_settings.json by an older install is re-rooted onto this copy of the
project instead of breaking it.
"""

from file_safety import validate_existing
import json
import os
import tempfile
from storage_resolver import path as storage_path
from pathlib import Path
from threading import Lock

PROJECT_ROOT = Path(__file__).resolve().parent.parent
SETTINGS_FILE = storage_path('settings')

_lock = Lock()

# Each entry: key, label, group (for the frontend's section headings), type
# (text/number/toggle/select), choices (select only), default (mirrors the
# value this replaces today), requires_restart (whether the owning module
# only reads this at process start, so an edit needs a manual restart to
# take effect), help (shown under the field in the UI).
SCHEMA = [
    # --- AI: LLM / Ollama ---
    {"key": "ollama_model", "label": "LLM model", "group": "ai_llm", "type": "text",
     "default": "qwen2.5-14b-radar", "requires_restart": False,
     "help": "Ollama model name used for answer generation."},
    {"key": "ollama_base_url", "label": "Ollama server URL", "group": "ai_llm", "type": "text",
     "default": "http://localhost:11434", "requires_restart": False,
     "help": "Base URL of the Ollama server."},

    # --- AI: STT ---
    {"key": "stt_model", "label": "STT model path", "group": "ai_stt", "type": "text",
     "default": "media/stt_models/whisper-hinglish-preview-ct2",
     "requires_restart": True, "path": True,
     "help": "Cached faster-whisper model name, or a model folder relative to the "
             "project root (for example media/stt_models/whisper-hinglish-preview-ct2)."},
    {"key": "stt_device", "label": "STT device", "group": "ai_stt", "type": "select",
     "choices": ["cuda", "cpu"], "default": "cuda", "requires_restart": True},
    {"key": "stt_compute_type", "label": "STT compute type", "group": "ai_stt", "type": "select",
     "choices": ["float16", "int8", "float32"], "default": "float16", "requires_restart": True},
    {"key": "stt_use_domain_prompt", "label": "Prompt conditioning",
     "group": "ai_stt", "type": "toggle", "default": False, "requires_restart": False,
     "help": "The default Hinglish fine-tune hallucinates with prompt conditioning. Leave this off unless the STT model is a stock Whisper checkpoint."},

    # --- AI: TTS ---
    {"key": "tts_maya_url", "label": "Maya TTS service URL", "group": "ai_tts", "type": "text",
     "default": "http://127.0.0.1:8080", "requires_restart": True},
    {"key": "tts_maya_voice", "label": "Maya voice", "group": "ai_tts", "type": "text",
     "default": "Nivedita", "requires_restart": False,
     "help": "Installed Maya voice used for English, Hindi and Hinglish."},
    {"key": "tts_maya_autostart", "label": "Start local Maya automatically", "group": "ai_tts", "type": "toggle",
     "default": True, "requires_restart": True},
    {"key": "tts_maya_distribution", "label": "Maya WSL distribution", "group": "ai_tts", "type": "text",
     "default": "Ubuntu", "requires_restart": True},
    {"key": "tts_maya_repository", "label": "Maya Linux repository", "group": "ai_tts", "type": "text",
     "default": "~/tts-tests/maya3-tts-test-SERVER", "requires_restart": True},
    {"key": "tts_maya3_url", "label": "Maya 3 TTS service URL", "group": "ai_tts", "type": "text",
     "default": "http://127.0.0.1:8080", "requires_restart": True},
    {"key": "tts_maya3_voice", "label": "Maya 3 voice", "group": "ai_tts", "type": "text",
     "default": "Nivedita", "requires_restart": False,
     "help": "Installed Maya 3 named voice used for NAVIKA speech."},
    {"key": "tts_maya3_autostart", "label": "Start Maya 3 automatically", "group": "ai_tts", "type": "toggle",
     "default": True, "requires_restart": True},
    {"key": "tts_maya3_distribution", "label": "Maya 3 WSL distribution", "group": "ai_tts", "type": "text",
     "default": "Ubuntu", "requires_restart": True},
    {"key": "tts_maya3_repository", "label": "Maya 3 Linux repository", "group": "ai_tts", "type": "text",
     "default": "~/tts-tests/maya3-tts-test-SERVER", "requires_restart": True},
    {"key": "tts_english_voice", "label": "English voice (Kokoro)", "group": "ai_tts", "type": "text",
     "default": "hf_alpha", "requires_restart": False},
    {"key": "tts_hinglish_voice", "label": "Hinglish voice (Kokoro)", "group": "ai_tts", "type": "text",
     "default": "hf_beta", "requires_restart": False},

    # --- AI: retrieval tuning ---
    {"key": "rag_top_k", "label": "Vector search candidate pool (top-k)", "group": "ai_retrieval",
     "type": "number", "default": 80, "min": 1, "max": 1000, "integer": True, "requires_restart": False},
    {"key": "rag_lexical_top_k", "label": "Lexical / BM25 candidate pool", "group": "ai_retrieval",
     "type": "number", "default": 80, "min": 1, "max": 1000, "integer": True, "requires_restart": False},

    # --- AI: validation / AR ---
    {"key": "validation_confidence_threshold", "label": "AR marker detection confidence",
     "group": "ai_validation", "type": "number", "default": 0.05, "min": 0, "max": 1, "step": 0.01, "requires_restart": False,
     "help": "Minimum YOLO-World detection confidence accepted during validation steps."},

    # --- AI: conversation memory ---
    {"key": "conversation_memory_ttl_minutes", "label": "Follow-up memory duration (minutes)",
     "group": "ai_conversation", "type": "number", "default": 20, "min": 0, "max": 1440, "requires_restart": False,
     "help": "How long NAVIKA keeps the recent question and answer for follow-ups like \u201cand where is it located?\u201d before forgetting them."},
    {"key": "conversation_memory_max_turns", "label": "Follow-up memory depth (turns)",
     "group": "ai_conversation", "type": "number", "default": 4, "min": 0, "max": 50, "integer": True, "requires_restart": False,
     "help": "How many recent question and answer pairs are kept per conversation."},

    # --- Website: security ---
    {"key": "session_ttl_hours", "label": "Session length (hours)", "group": "site_security",
     "type": "number", "default": 10, "min": 1, "max": 720, "requires_restart": False},
    {"key": "lockout_threshold", "label": "Failed logins before lockout", "group": "site_security",
     "type": "number", "default": 5, "min": 1, "max": 100, "integer": True, "requires_restart": False},
    {"key": "lockout_window_minutes", "label": "Lockout duration (minutes)", "group": "site_security",
     "type": "number", "default": 15, "min": 1, "max": 1440, "requires_restart": False},
    # --- Website: uploads ---
    {"key": "document_allowed_extensions", "label": "Allowed document file types",
     "group": "site_uploads", "type": "text",
     "default": ".doc,.docx,.pdf,.txt,.mp4,.mov,.avi,.mkv,.webm,.ppt,.pptx,.jpg,.jpeg,.png,.gif,.webp",
     "requires_restart": False, "help": "Comma-separated, including the dot (for example .pdf,.docx)."},

    # --- Website: branding ---
    {"key": "site_name", "label": "Site name", "group": "site_branding", "type": "text",
     "default": "NAVIKA", "requires_restart": False},
    {"key": "logo_path", "label": "Logo URL", "group": "site_branding", "type": "text",
     "default": "/static/branding/NavikaLogo.png", "requires_restart": False},

    # --- Website: announcement banner ---
    {"key": "announcement_enabled", "label": "Show announcement banner", "group": "site_announcement",
     "type": "toggle", "default": False, "requires_restart": False},
    {"key": "announcement_text", "label": "Announcement text", "group": "site_announcement",
     "type": "text", "default": "", "requires_restart": False},

    # --- Website: feature switches ---
    {"key": "feature_validation_mode", "label": "Validation mode", "group": "site_features",
     "type": "toggle", "default": True, "requires_restart": False,
     "help": "When off, validation actions stay visible but explain that the Super Admin has paused them."},
    {"key": "feature_visual_guide", "label": "Visual / AR guide", "group": "site_features",
     "type": "toggle", "default": True, "requires_restart": False,
     "help": "When off, Visual Guide actions explain that this capability is temporarily unavailable."},
    {"key": "feature_screen_cast", "label": "Screen cast / Quest gateway", "group": "site_features",
     "type": "toggle", "default": True, "requires_restart": False,
     "help": "When off, Screen Cast remains visible with an unavailable notice for operators."},
    {"key": "feature_spares", "label": "Spare parts", "group": "site_features",
     "type": "toggle", "default": True, "requires_restart": False,
     "help": "When off, Spare Parts remains discoverable and explains who can re-enable it."},
    {"key": "feature_documents", "label": "Documents", "group": "site_features",
     "type": "toggle", "default": True, "requires_restart": False,
     "help": "When off, Documents remains discoverable and explains who can re-enable it."},
    {"key": "feature_conversation_memory", "label": "Multi-turn follow-up memory", "group": "site_features",
     "type": "toggle", "default": True, "requires_restart": False,
     "help": "When off, every question is answered independently with no memory of prior turns in the same conversation."},
    {"key": "visual_guide_identity_fields", "label": "Visual Guide: send component identity to Quest",
     "group": "site_features", "type": "toggle", "default": True, "requires_restart": False,
     "help": "Adds subsystem_id, component_id, component_source and catalog_version to each Quest step. "
             "Turn off to fall back to the legacy machine/part fields only."},
    {"key": "visual_guide_assistant_identity", "label": "Visual Guide: identify components in Assistant guides",
     "group": "site_features", "type": "toggle", "default": True, "requires_restart": False,
     "help": "When on, Assistant-generated guides get deterministic catalog identity (highlight only, never animation) "
             "for components named explicitly in a step. Off makes every Assistant guide text-only on Quest."},
]

_SCHEMA_BY_KEY = {item["key"]: item for item in SCHEMA}

# Top-level project folders a path setting may legitimately point into. Used
# to re-root a stale absolute path (from a different machine or a differently
# named project folder) onto this copy -- see _portable_path().
_PROJECT_SUBDIRS = ("media", "data", "web", "docs", "backend", "Tools", "screen_copy_web")


def _portable_path(raw_value):
    """Normalizes a path setting to a project-root-relative, forward-slashed
    path whenever it can be recognized as pointing inside the project.

    Three cases matter in practice:
      * already relative ("media/stt_models/...")  -> returned unchanged;
      * absolute inside THIS project folder        -> made relative;
      * absolute inside a *former* project folder  -> re-rooted, so copying
        the project to another PC (or renaming its folder) doesn't leave
        site_settings.json pointing at a path that no longer exists.

    Anything that isn't recognizable as a project path -- a bare
    faster-whisper model name like "small", or a deliberate path to a model
    kept outside the project -- is returned untouched.
    """
    value = (raw_value or "").strip()
    if not value:
        return value

    candidate = Path(value)
    if not candidate.is_absolute():
        return value

    try:
        return candidate.resolve().relative_to(PROJECT_ROOT).as_posix()
    except ValueError:
        pass

    # Absolute, but not under this project root: rebuild it from the last
    # recognizable project subfolder onward (e.g. "...\OldFolder\media\
    # stt_models\x" -> "media/stt_models/x") and keep it only if that exists
    # here, so an intentional outside-the-project path is left alone.
    parts = candidate.parts
    for index in range(len(parts) - 1, -1, -1):
        if parts[index] in _PROJECT_SUBDIRS:
            relative = Path(*parts[index:]).as_posix()
            if (PROJECT_ROOT / relative).exists():
                return relative
            break
    return value


def _normalize(item, value):
    """Applies _portable_path() to path-typed settings, passes others through."""
    return _portable_path(value) if item.get("path") else value


def absolute_path(value):
    """Resolves a project-relative path against the project root. Returns the
    value unchanged when it isn't a project path (a bare model name, or a
    path to something deliberately kept outside the project), so callers can
    hand the result straight to the library that consumes it.

    Also useful for env-var overrides (STT_MODEL and friends), which the
    README documents as project-relative but which would otherwise resolve
    against the launching process's working directory."""
    if not value:
        return value
    candidate = Path(value)
    if candidate.is_absolute():
        return str(candidate)
    resolved = PROJECT_ROOT / candidate
    return str(resolved) if resolved.exists() else value


def get_path(key):
    """A path setting as an absolute path string -- see absolute_path()."""
    return absolute_path(get(key))


def schema():
    """Field definitions the superadmin frontend renders its form from."""
    return [dict(item) for item in SCHEMA]


def _defaults():
    return {item["key"]: item["default"] for item in SCHEMA}


def _load_locked():
    """Caller must already hold _lock."""
    if not SETTINGS_FILE.exists():
        return _defaults()
    try:
        with open(SETTINGS_FILE, "r", encoding="utf-8") as f:
            stored = json.load(f)
    except (json.JSONDecodeError, OSError):
        return _defaults()
    values = _defaults()
    values.update({
        k: _normalize(_SCHEMA_BY_KEY[k], v)
        for k, v in stored.items()
        if k in _SCHEMA_BY_KEY
    })
    return values


def _save_locked(values):
    """Caller must already hold _lock. Atomic write: temp file + os.replace,
    so a crash mid-write never leaves a half-written settings file."""
    validate_existing(SETTINGS_FILE, None)
    SETTINGS_FILE.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_path = tempfile.mkstemp(
        dir=str(SETTINGS_FILE.parent), prefix=".site_settings_", suffix=".tmp"
    )
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(values, f, indent=2)
        os.replace(tmp_path, SETTINGS_FILE)
    except Exception:
        try:
            os.remove(tmp_path)
        except OSError:
            pass
        raise


def get_all():
    """Every setting's current value (stored value, or default if unset)."""
    with _lock:
        return _load_locked()


def get(key, default=None):
    """One setting's current value. Falls back to the schema default (not
    the `default` argument) when the key is known but unset, so a caller
    doesn't need to duplicate the schema's default in every call site."""
    with _lock:
        values = _load_locked()
    if key in values:
        return values[key]
    item = _SCHEMA_BY_KEY.get(key)
    return item["default"] if item else default


def _coerce(item, raw_value):
    kind = item["type"]
    if kind == "toggle":
        return bool(raw_value)
    if kind == "number":
        try:
            num = float(raw_value)
        except (TypeError, ValueError):
            raise ValueError(f"{item['key']} must be a number")
        if num != num or num in (float("inf"), float("-inf")):
            raise ValueError(f"{item['key']} must be a number")
        if item.get("integer") and not num.is_integer():
            raise ValueError(f"{item['label']} must be a whole number")
        if "min" in item and num < item["min"]:
            raise ValueError(f"{item['label']} must be at least {item['min']}")
        if "max" in item and num > item["max"]:
            raise ValueError(f"{item['label']} must be at most {item['max']}")
        return int(num) if num.is_integer() else num
    if kind == "select":
        choices = item.get("choices") or []
        if raw_value not in choices:
            raise ValueError(f"{item['key']} must be one of {choices}")
        return raw_value
    return _normalize(item, "" if raw_value is None else str(raw_value))


def set_values(updates):
    """Validates and merges `updates` (dict of key -> new value) into the
    stored settings, writing once. Returns (changed_keys, restart_required_keys).

    Raises ValueError naming the offending key on an unknown key or a value
    that fails its field's type/choice validation -- nothing is written if
    any update in the batch is invalid, so a save never partially applies.
    """
    unknown = [k for k in updates if k not in _SCHEMA_BY_KEY]
    if unknown:
        raise ValueError(f"Unknown setting(s): {', '.join(sorted(unknown))}")

    coerced_updates = {
        key: _coerce(_SCHEMA_BY_KEY[key], raw_value) for key, raw_value in updates.items()
    }

    with _lock:
        values = _load_locked()
        changed = []
        restart_required = []
        for key, coerced in coerced_updates.items():
            if values.get(key) != coerced:
                values[key] = coerced
                changed.append(key)
                if _SCHEMA_BY_KEY[key].get("requires_restart"):
                    restart_required.append(key)
        if changed:
            _save_locked(values)
    return changed, restart_required
