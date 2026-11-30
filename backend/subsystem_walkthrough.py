"""Canonical subsystem records used by the reference and maintenance APIs.

The subsystem JSON files are the source of truth.  Keeping the small amount
of routing logic here prevents corpus-wide questions (such as "list all
subsystems") from being answered from an incomplete top-k retrieval result.
"""

from copy import deepcopy
import json
import logging
from functools import lru_cache
from storage_resolver import path as storage_path
from pathlib import Path
import re
from urllib.parse import quote


log = logging.getLogger("subsystem_walkthrough")
PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATASET_DIR = storage_path('dataset')

# This order is intentional: it is the canonical order shown in the UI and
# used when answering inventory questions.
SUBSYSTEM_CODES = (
    "AAG", "ADPG", "CPR", "DAVC", "EC", "EDR",
    "EMCU", "PAU", "PCR", "TCU", "UPS",
)

# The equipment guide's "Visual Reference" filmstrip is sourced only from this
# curated, per-subsystem folder (one "<CODE> IMAGES" subfolder per subsystem) --
# not from the general manual-scan library in reference_gallery.py, whose
# fuzzy name-based matching could surface pictures unrelated to the subsystem
# being viewed. URLs are served from the "/static/subsystem-media" mount
# (see rag_server.py), which points straight at this directory.
SUBSYSTEM_MEDIA_DIR = PROJECT_ROOT / "media" / "SUBSYSTEMS"
SUBSYSTEM_MEDIA_URL_PREFIX = "/static/subsystem-media"
_MEDIA_IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg"}


def _normalized(value):
    return " ".join(re.sub(r"[^a-z0-9]+", " ", str(value).lower()).split())


@lru_cache(maxsize=1)
def _records():
    """Load and validate every documented subsystem once per process."""
    records = {}
    for code in SUBSYSTEM_CODES:
        path = DATASET_DIR / code / "data.json"
        try:
            with path.open("r", encoding="utf-8-sig") as handle:
                record = json.load(handle)
        except (OSError, json.JSONDecodeError) as exc:
            log.error("Could not load subsystem record %s: %s", path, exc)
            continue
        if not isinstance(record, dict):
            log.error("Subsystem record %s is not a JSON object", path)
            continue
        # The directory is authoritative.  Normalising this field also keeps
        # endpoint lookups stable if a record contains inconsistent casing.
        record["subsystem"] = code
        records[code] = record
    return records


def _clean_media_image_name(filename):
    return " ".join(Path(filename).stem.replace("_", " ").split())


def _subsystem_media_folder(code):
    """Find this code's "<CODE> IMAGES" folder, tolerating case differences."""
    if not SUBSYSTEM_MEDIA_DIR.is_dir():
        return None
    target = f"{code} images".casefold()
    for entry in sorted(SUBSYSTEM_MEDIA_DIR.iterdir()):
        if entry.is_dir() and entry.name.casefold() == target:
            return entry
    return None


@lru_cache(maxsize=None)
def _images_for(code):
    folder = _subsystem_media_folder(code)
    if folder is None:
        return ()
    files = sorted(
        (f for f in folder.iterdir() if f.is_file() and f.suffix.lower() in _MEDIA_IMAGE_EXTENSIONS),
        key=lambda f: f.name.lower(),
    )
    return tuple(
        {
            "category": code,
            "name": _clean_media_image_name(f.name),
            "url": f"{SUBSYSTEM_MEDIA_URL_PREFIX}/{quote(f.relative_to(SUBSYSTEM_MEDIA_DIR).as_posix())}",
        }
        for f in files
    )


def list_subsystems():
    """Return lightweight summaries for the subsystem picker."""
    summaries = []
    for code in SUBSYSTEM_CODES:
        record = _records().get(code)
        if not record:
            continue
        summaries.append({
            "code": code,
            "full_name": record.get("full_name") or code,
            "description": record.get("description") or "",
            "fault_count": len(record.get("faults") or []),
            "image_count": len(_images_for(code)),
        })
    return summaries


def company_record(code):
    """The Company subsystem record, without this ship's customizations."""
    record = _records().get(str(code or "").strip().upper())
    return deepcopy(record) if record is not None else None


def get_subsystem(code):
    """Return one complete subsystem record, or ``None`` for an unknown code.

    Maintenance tasks and test procedures are the ship's effective content
    (Company record plus ship overrides; see ship_overrides.py)."""
    import ship_overrides
    normalized_code = str(code or "").strip().upper()
    record = _records().get(normalized_code)
    if record is None:
        return None
    result = ship_overrides.effective("maintenance", normalized_code, record)
    result = ship_overrides.effective("procedures", normalized_code, result)
    result["images"] = [dict(image) for image in _images_for(normalized_code)]
    return result


def _question_text(question):
    text = _normalized(question)
    # Common ASR transcription/typing errors seen in operator queries.
    return text.replace("susbystems", "subsystems").replace("subsytems", "subsystems")


def is_inventory_question(question):
    """Match requests for the complete inventory, not questions about subsets."""
    text = _question_text(question).replace("whatare", "what are")
    if "subsystem" not in text:
        return False

    # These ask for relationships, attributes, or a subset and must continue
    # through RAG instead of receiving the canonical full list.
    if re.search(
        r"\b(?:which|compare|function|located|location|above deck|below deck|"
        r"receive|receives|connected|connect|supply|power)\b",
        text,
    ):
        return False

    return bool(
        re.search(r"\bhow many\b.*\bsubsystems?\b", text)
        or re.search(r"\b(?:total|number|count)\b.*\bsubsystems?\b", text)
        or re.search(r"\b(?:list|name|enumerate)\b.*\bsubsystems?\b", text)
        or re.fullmatch(
            r"(?:what are )?(?:the )?(?:3d asr |radar )?subsystems?"
            r"(?: (?:there )?(?:in|of) (?:the )?(?:3d asr|radar))?",
            text,
        )
        or re.fullmatch(
            r"what are (?:the )?subsystems? (?:there )?(?:in|of) "
            r"(?:the )?(?:3d asr|radar)",
            text,
        )
    )


def subsystem_inventory_answer(language="en"):
    subsystems = list_subsystems()
    entries = "; ".join(
        f"{item['code']} - {item['full_name']}" for item in subsystems
    )
    if language in {"hi", "hinglish"}:
        return (
            f"3D ASR mein {len(subsystems)} documented major subsystems hain: "
            f"{entries}."
        )
    return (
        f"The 3D ASR has {len(subsystems)} documented major subsystems: "
        f"{entries}."
    )


def match_overview_question(question):
    """Return the code for a direct subsystem-definition request, if any.

    Keep this deliberately narrow so questions about LEDs, procedures, faults,
    connections, or specifications continue through retrieval.
    """
    text = _question_text(question).replace("abput", "about")
    codes = "|".join(code.lower() for code in SUBSYSTEM_CODES)
    patterns = (
        rf"(?:{codes})",
        rf"what is (?:the )?(?:{codes})(?: subsystem| rack| unit)?",
        rf"tell me about (?:the )?(?:{codes})(?: subsystem| rack| unit)?",
        rf"(?:describe|explain) (?:the )?(?:{codes})(?: subsystem| rack| unit)?",
        rf"what does (?:{codes}) (?:do|stand for)",
    )
    if not any(re.fullmatch(pattern, text) for pattern in patterns):
        return None
    for code in SUBSYSTEM_CODES:
        if re.search(rf"\b{code.lower()}\b", text):
            return code
    return None


def subsystem_overview_answer(code, language="en"):
    """Build a definition from the authoritative subsystem JSON record."""
    record = _records().get(str(code or "").upper())
    if not record:
        return ""
    label = f"{record['subsystem']} - {record.get('full_name', record['subsystem'])}"
    description = (record.get("description") or "").strip()
    if language in {"hi", "hinglish"}:
        return f"{label}: {description}"
    return f"{label}: {description}"


def is_power_flow_question(question):
    """Match requests for the complete ship-to-radar distribution path."""
    text = _question_text(question)
    if not re.search(r"\b(?:power|supply)\b", text):
        return False
    return bool(
        re.search(r"\bcomplete power flow\b", text)
        or re.search(r"\bpower (?:distribution |supply )?(?:flow|path)\b", text)
        or (
            re.search(r"\bship(?:s)?\b", text)
            and re.search(r"\bradar subsystems?\b", text)
            and re.search(r"\b(?:flow|path|reach|reaches|from|to)\b", text)
        )
    )


def power_flow_answer(language="en"):
    """Build the canonical power-flow answer from PAU, UPS, and EDR records."""
    pau = _records().get("PAU", {})
    ups = _records().get("UPS", {})
    edr = _records().get("EDR", {})
    pau_specs = pau.get("specifications") or {}
    ups_specs = ups.get("specifications") or {}
    edr_specs = edr.get("specifications") or {}

    pau_i = (pau_specs.get("PAU-I") or {}).get("output", "")
    pau_ii = (pau_specs.get("PAU-II") or {}).get("output", "")
    ups_output = ups_specs.get("output", "")
    edr_inputs = ", ".join(edr_specs.get("input_sources") or [])

    facts = (
        f"PAU-I provides {pau_i}; PAU-II provides {pau_ii}. "
        f"The UPS provides {ups_output}. "
        f"The EDR receives {edr_inputs}, conditions and distributes these supplies "
        "to AAG, CPR, PCR, TCU, the Engineering Console and other accessories. "
        "The UPS-backed critical loads are CPR, PCR and EC."
    )
    if language in {"hi", "hinglish"}:
        return "Ship supply se radar subsystem tak power flow: " + facts
    return "Complete ship-supply-to-radar power flow: " + facts
