"""Authoritative Visual Guide sessions for the Quest client.

The browser starts a guide, but only the server advances it.  Unity receives
one event at a time through ``visual_transport`` and must echo the current step
and a stable request id for Next/Query actions. This prevents double taps,
retries, reconnects, and mid-guide questions from skipping or repeating steps.
Approved fixed faults retain their mapped 3D metadata. A technician may also
explicitly send a grounded Assistant answer as instruction-only guidance; those
steps never claim generated 3D actions.
"""

from __future__ import annotations

from file_safety import validate_existing
import copy
import json
import logging
import re
import tempfile
import threading
import uuid
from datetime import datetime, timezone
from storage_resolver import path as storage_path
from pathlib import Path

import visual_transport
import visual_guide_audio
import parts_catalog
import settings_store


log = logging.getLogger("visual_guide_service")
PROJECT_ROOT = Path(__file__).resolve().parent.parent
FAULT_DATA_FILE = storage_path('faults')
STATE_FILE = storage_path('visual_guides')
_lock = threading.RLock()

_NUMBERED_STEP_RE = re.compile(
    r"^\s*(?:step|action)\s*(\d+)\s*[:.)-]\s*(.*)\s*$",
    re.IGNORECASE,
)
_PLAIN_ACTION_RE = re.compile(
    r"^\s*(?:action|k(?:a+)?m)\s*:\s*(.+)\s*$",
    re.IGNORECASE,
)
_METADATA_RE = re.compile(
    r"^\s*(?:potential reason|safety warnings?|tools required)\s*:",
    re.IGNORECASE,
)
_GUIDE_EVENT_TYPES = {
    "visual_guide_step",
    "visual_guide_completed",
    "visual_guide_query_answer",
}


def _safe_json_for_log(payload):
    """Serialize a Visual Guide payload without flooding logs with audio bytes."""
    sanitized = copy.deepcopy(payload)
    if isinstance(sanitized, dict) and "audio_base64" in sanitized:
        audio = sanitized.get("audio_base64") or ""
        sanitized["audio_base64"] = f"<omitted base64: {len(audio)} characters>"
    return json.dumps(sanitized, ensure_ascii=False, default=str, sort_keys=True)


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _empty_state():
    return {"sessions": {}}


def _load_state():
    if not STATE_FILE.exists():
        return _empty_state()
    try:
        with open(STATE_FILE, "r", encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, json.JSONDecodeError):
        log.exception("Visual Guide state could not be loaded from %s; using empty state.", STATE_FILE)
        return _empty_state()
    if not isinstance(data, dict) or not isinstance(data.get("sessions"), dict):
        log.error("Visual Guide state has an invalid JSON structure: file=%s", STATE_FILE)
        return _empty_state()
    return {"sessions": data["sessions"]}


def _save_state(data):
    validate_existing(STATE_FILE, {"sessions": dict})
    STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        mode="w",
        encoding="utf-8",
        dir=STATE_FILE.parent,
        prefix="visual_guides_",
        suffix=".tmp",
        delete=False,
    ) as temporary:
        json.dump(data, temporary, indent=2, ensure_ascii=False)
        temporary.write("\n")
        temporary_path = Path(temporary.name)
    temporary_path.replace(STATE_FILE)


def _load_faults():
    try:
        with open(FAULT_DATA_FILE, "r", encoding="utf-8") as handle:
            rows = json.load(handle)
    except (OSError, json.JSONDecodeError):
        log.exception("Visual Guide fault catalog could not be loaded: file=%s", FAULT_DATA_FILE)
        return []
    if not isinstance(rows, list):
        log.error("Visual Guide fault catalog must contain a JSON array: file=%s", FAULT_DATA_FILE)
        return []
    return rows


def _extract_steps(text):
    """Return ordered instructions from both ``Step N`` and ``Action N`` text."""
    steps = []
    current = None
    for raw_line in (text or "").splitlines():
        line = raw_line.strip()
        if not line:
            continue
        numbered = _NUMBERED_STEP_RE.match(line)
        if numbered:
            if current and current["instruction"]:
                steps.append(current)
            current = {
                "source_number": int(numbered.group(1)),
                "instruction": numbered.group(2).strip(),
            }
            continue
        plain_action = _PLAIN_ACTION_RE.match(line)
        if plain_action:
            if current and current["instruction"]:
                steps.append(current)
            current = {
                "source_number": len(steps) + 1,
                "instruction": plain_action.group(1).strip(),
            }
            continue
        if _METADATA_RE.match(line):
            if current and current["instruction"]:
                steps.append(current)
                current = None
            continue
        if current:
            current["instruction"] = (current["instruction"] + " " + line).strip()
    if current and current["instruction"]:
        steps.append(current)

    # Source documents occasionally restart numbering.  The wire contract is
    # always a simple contiguous 1..N sequence controlled by this service.
    return [
        {"step_number": index, "instruction": item["instruction"]}
        for index, item in enumerate(steps, start=1)
        if item["instruction"]
    ]


def _hindi_steps_for_fault(fault, faults, english_step_count):
    text = (fault.get("fixed_answer_hi") or "").strip()
    if not text:
        subsystem = str(fault.get("subsystem", "")).strip().casefold()
        fault_name = str(fault.get("fault_name", "")).strip().casefold()
        source = next(
            (
                candidate for candidate in faults
                if str(candidate.get("subsystem", "")).strip().casefold() == subsystem
                and str(candidate.get("fault_name", "")).strip().casefold() == fault_name
                and (candidate.get("fixed_answer_hi") or "").strip()
            ),
            None,
        )
        text = (source.get("fixed_answer_hi") or "").strip() if source else ""

    steps = _extract_steps(text)
    # A few source rows contain the English action block followed by its Hindi
    # translation. The final N actions are the translated authoritative block.
    if english_step_count and len(steps) >= english_step_count:
        steps = steps[-english_step_count:]
    return [
        {"step_number": index, "instruction": item["instruction"]}
        for index, item in enumerate(steps, start=1)
    ]


def get_guide(fault_id):
    normalized = (fault_id or "").strip()
    if not normalized:
        return None
    faults = _load_faults()
    fault = next(
        (row for row in faults if str(row.get("fault_id", "")).strip() == normalized),
        None,
    )
    if not fault:
        return None
    english_steps = _extract_steps(fault.get("fixed_answer", ""))
    if not english_steps:
        return None
    hindi_steps = _hindi_steps_for_fault(fault, faults, len(english_steps))
    hindi_by_number = {item["step_number"]: item["instruction"] for item in hindi_steps}
    trigger = (fault.get("animation_trigger") or normalized).strip()
    structured_steps = parts_catalog.structure_guide_steps(fault, english_steps, include_identity=True)
    steps = []
    for item, structured in zip(english_steps, structured_steps):
        number = item["step_number"]
        steps.append({
            "step_number": number,
            "title": f"Step {number}",
            "instruction": item["instruction"],
            "instruction_hi": hindi_by_number.get(number, ""),
            "animation_id": f"{trigger}_step_{number}",
            **structured,
        })
    guide = {
        "guide_id": f"vg_{normalized}",
        "fault_id": normalized,
        "title": (fault.get("fault_name") or normalized).strip(),
        "fault_animation_trigger": trigger,
        "total_steps": len(steps),
        "steps": steps,
    }
    # Guide construction also runs during /ask to advertise availability. Keep
    # it below INFO so the log does not imply that every step was sent.
    log.debug(
        "Visual Guide definition resolved: fault_id=%s guide_id=%s total_steps=%d",
        normalized,
        guide["guide_id"],
        guide["total_steps"],
    )
    return guide


def guide_summary(fault_id):
    guide = get_guide(fault_id)
    if not guide:
        return {
            "visual_guide_available": False,
            "visual_guide_id": None,
            "visual_guide_title": None,
            "visual_guide_step_count": 0,
        }
    return {
        "visual_guide_available": True,
        "visual_guide_id": guide["guide_id"],
        "visual_guide_title": guide["title"],
        "visual_guide_step_count": guide["total_steps"],
    }


def _step_for(guide, number):
    if not number or number < 1 or number > guide["total_steps"]:
        return None
    return guide["steps"][number - 1]


def _guide_for_session(session):
    """Return persisted Assistant steps or resolve the approved fault guide."""
    if not session:
        return None
    stored = session.get("guide")
    if isinstance(stored, dict) and stored.get("steps"):
        return copy.deepcopy(stored)
    return get_guide(session.get("fault_id"))


def _public_session(session, guide=None):
    guide = guide or _guide_for_session(session)
    result = copy.deepcopy(session)
    result.pop("processed_requests", None)
    result["guide_title"] = guide["title"] if guide else ""
    result["total_steps"] = guide["total_steps"] if guide else 0
    result["current_step_data"] = (
        copy.deepcopy(_step_for(guide, int(session.get("current_step", 0))))
        if guide else None
    )
    return result


def _step_payload(session, guide, step_number, recovered=False):
    step = _step_for(guide, step_number)
    language = session.get("language", "en")
    instruction = (
        step.get("instruction_hi") or step["instruction"]
        if language in {"hi", "hinglish"}
        else step["instruction"]
    )
    audio = visual_guide_audio.get_step_audio_payload(
        guide["fault_id"], step_number, instruction, language
    )
    payload = {
        "visual_guide_session_id": session["visual_guide_session_id"],
        "guide_id": guide["guide_id"],
        "fault_id": guide["fault_id"],
        "original_question": session.get("original_question", ""),
        "username": session.get("username", ""),
        "step_number": step_number,
        "total_steps": guide["total_steps"],
        "title": step["title"],
        "instruction": instruction,
        "language": language,
        "machine": step.get("machine", ""),
        "part": step.get("part", ""),
        "action": step.get("action", ""),
        "catalog_match": step.get("catalog_match", "none"),
        # Every part this step actually names, each with its own resolved
        # action. Additive: older clients that only read `part`/`action`
        # keep working unchanged. See parts_catalog.structure_guide_steps.
        "parts": step.get("parts", []),
        "animation_id": step["animation_id"],
        "fault_animation_trigger": guide["fault_animation_trigger"],
        # Assistant guidance remains readable/narrated, but Unity must not
        # attempt an unmapped 3D command from generated prose.
        "guide_mode": guide.get("mode", "approved_fixed_fault"),
        "audio_runtime_fallback": not bool(audio.get("audio_available")),
        "recovered": bool(recovered),
        **audio,
    }
    if settings_store.get("visual_guide_identity_fields", True):
        # Additive identity contract; legacy machine/part/action fields above
        # are unchanged so older APKs keep working.
        payload.update({
            "subsystem_id": step.get("subsystem_id", ""),
            "component_id": step.get("component_id", ""),
            "component_source": step.get("component_source", parts_catalog.SOURCE_NONE),
            # Assistant guides only: step_text, or guide_context when the
            # subsystem was inherited from the guide's other steps.
            "subsystem_source": step.get("subsystem_source", ""),
            "catalog_version": parts_catalog.catalog_fingerprint(),
        })
    else:
        payload["parts"] = [
            {key: item.get(key) for key in ("part", "action", "catalog_match")}
            for item in payload["parts"]
        ]
    return payload


def _log_guide_identity(session_id, guide):
    """Log the structured visual identity of every step once per guide start.

    One line per step lets a Quest log line ([VisualResolve]/[VisualOutcome])
    be traced back to exactly what the server resolved and from which
    catalog version, without logging again on every Next.
    """
    catalog = parts_catalog.catalog_fingerprint()
    mode = guide.get("mode", "approved_fixed_fault")
    for step in guide["steps"]:
        log.info(
            "Visual Guide identity: session_id=%s guide_id=%s mode=%s step=%d/%d "
            "machine=%r part=%r action=%r catalog_match=%s parts=%s catalog=%s",
            session_id,
            guide["guide_id"],
            mode,
            step["step_number"],
            guide["total_steps"],
            step.get("machine", ""),
            step.get("part", ""),
            step.get("action", ""),
            step.get("catalog_match", "none"),
            [
                f"{item.get('part', '')}:{item.get('action', '')}:{item.get('catalog_match', '')}"
                for item in step.get("parts", [])
            ],
            catalog,
        )
        if step.get("catalog_match", "none") == "none":
            # Quest shows such a step as text only; make that visible here
            # instead of failing silently on the headset.
            log.warning(
                "Visual Guide step without identity: session_id=%s guide_id=%s mode=%s step=%d/%d "
                "instruction=%r",
                session_id,
                guide["guide_id"],
                mode,
                step["step_number"],
                guide["total_steps"],
                step.get("instruction", ""),
            )


def _enqueue_step(session, guide, step_number, recovered=False):
    return visual_transport.enqueue_event(
        session["visual_session_id"],
        "visual_guide_step",
        _step_payload(session, guide, step_number, recovered),
    )


def _enqueue_complete(session, guide):
    return visual_transport.enqueue_event(
        session["visual_session_id"],
        "visual_guide_completed",
        {
            "visual_guide_session_id": session["visual_guide_session_id"],
            "guide_id": guide["guide_id"],
            "fault_id": guide["fault_id"],
            "total_steps": guide["total_steps"],
            "message": "Visual guide completed",
        },
    )


def _remember_request(session, request_id, action, result):
    processed = session.setdefault("processed_requests", {})
    processed[request_id] = {"action": action, "result": copy.deepcopy(result)}
    # Bound persisted idempotency data while retaining the latest operations.
    while len(processed) > 100:
        processed.pop(next(iter(processed)))


def start_session(
    fault_id,
    original_question,
    username,
    device_id,
    visual_session_id,
    language="en",
):
    log.info(
        "Visual Guide start requested: fault_id=%s device_id=%s visual_session_id=%s language=%s",
        fault_id,
        device_id,
        visual_session_id,
        language,
    )
    guide = get_guide(fault_id)
    if not guide:
        log.warning("Visual Guide start rejected: fault_id=%s reason=guide_unavailable", fault_id)
        return "guide_unavailable", "No Visual Guide is configured for this fixed fault", None
    if not (device_id or "").strip() or not (visual_session_id or "").strip():
        log.warning(
            "Visual Guide start rejected: fault_id=%s device_id=%s visual_session_id=%s reason=invalid_device",
            fault_id,
            device_id,
            visual_session_id,
        )
        return "invalid_device", "An active Quest visual session is required", None

    normalized_language = (language or "en").strip().lower()
    if normalized_language not in {"en", "hi", "hinglish"}:
        normalized_language = "en"
    session_id = "visual-guide-" + uuid.uuid4().hex
    session = {
        "visual_guide_session_id": session_id,
        "guide_id": guide["guide_id"],
        "fault_id": guide["fault_id"],
        "guide": copy.deepcopy(guide),
        "original_question": (original_question or "").strip(),
        "username": (username or "").strip(),
        "language": normalized_language,
        "device_id": (device_id or "").strip(),
        "visual_session_id": (visual_session_id or "").strip(),
        "current_step": 1,
        "status": "active",
        "pending_query": None,
        "last_step_event_id": None,
        "processed_requests": {},
        "created_utc": _now(),
        "updated_utc": _now(),
        "completed_utc": None,
    }
    with _lock:
        visual_transport.discard_events(
            session["visual_session_id"], _GUIDE_EVENT_TYPES
        )
        event = _enqueue_step(session, guide, 1)
        if not event:
            log.warning(
                "Visual Guide first step could not be queued: session_id=%s visual_session_id=%s",
                session_id,
                session["visual_session_id"],
            )
            return "invalid_device", "The selected Quest session is no longer active", None
        session["last_step_event_id"] = event["id"]
        state = _load_state()
        # A device has one authoritative guide.  Supersede older unfinished
        # sessions so stale Next taps cannot operate on a previous procedure.
        for existing in state["sessions"].values():
            if (
                existing.get("device_id") == session["device_id"]
                and existing.get("status") not in {"completed", "cancelled", "superseded"}
            ):
                existing["status"] = "superseded"
                existing["updated_utc"] = _now()
        state["sessions"][session_id] = session
        _save_state(state)
    log.info(
        "Visual Guide started: session_id=%s fault_id=%s step=1/%d event_id=%s",
        session_id,
        guide["fault_id"],
        guide["total_steps"],
        event["id"],
    )
    _log_guide_identity(session_id, guide)
    return "ok", "Visual Guide started", _public_session(session, guide)


def start_ad_hoc_session(
    title,
    steps,
    original_question,
    username,
    device_id,
    visual_session_id,
    language="en",
):
    """Start a technician-selected Assistant procedure on one Quest.

    This route carries numbered text guidance only.  It intentionally leaves
    machine, part and animation fields empty instead of treating generated
    prose as an approved Digital Twin command.
    """
    cleaned_steps = []
    for raw_step in steps or []:
        instruction = str((raw_step or {}).get("instruction") or "").strip()
        if instruction:
            cleaned_steps.append(instruction[:2000])
    if not cleaned_steps:
        return "invalid_request", "At least one Assistant instruction is required", None
    if not (device_id or "").strip() or not (visual_session_id or "").strip():
        return "invalid_device", "An active Quest visual session is required", None

    normalized_language = (language or "en").strip().lower()
    if normalized_language not in {"en", "hi", "hinglish"}:
        normalized_language = "en"
    session_id = "visual-guide-" + uuid.uuid4().hex
    guide_token = uuid.uuid4().hex
    guide_title = str(title or "Assistant visual guide").strip()[:160] or "Assistant visual guide"
    # Assistant prose gets deterministic catalog identity unless the superadmin
    # turns it off (then it is text-only). It can only highlight components the step
    # names explicitly; action stays empty and guide_mode stays
    # assistant_instruction, so Unity never animates from generated text.
    if settings_store.get("visual_guide_assistant_identity", True):
        identities = parts_catalog.structure_assistant_steps(cleaned_steps)
    else:
        identities = [
            {"machine": "", "part": "", "action": "", "catalog_match": "none", "parts": [],
             "subsystem_id": "", "component_id": "", "component_source": parts_catalog.SOURCE_NONE}
            for _ in cleaned_steps
        ]
    guide = {
        "guide_id": "vg_assistant_" + guide_token,
        "fault_id": "assistant_" + guide_token,
        "title": guide_title,
        "fault_animation_trigger": "",
        "mode": "assistant_instruction",
        "total_steps": len(cleaned_steps),
        "steps": [
            {
                "step_number": index,
                "title": f"Step {index}",
                "instruction": instruction,
                "instruction_hi": "",
                "animation_id": "",
                **identity,
            }
            for index, (instruction, identity) in enumerate(zip(cleaned_steps, identities), start=1)
        ],
    }
    session = {
        "visual_guide_session_id": session_id,
        "guide_id": guide["guide_id"],
        "fault_id": guide["fault_id"],
        "guide": guide,
        "original_question": (original_question or "").strip(),
        "username": (username or "").strip(),
        "language": normalized_language,
        "device_id": (device_id or "").strip(),
        "visual_session_id": (visual_session_id or "").strip(),
        "current_step": 1,
        "status": "active",
        "pending_query": None,
        "last_step_event_id": None,
        "processed_requests": {},
        "created_utc": _now(),
        "updated_utc": _now(),
        "completed_utc": None,
    }
    with _lock:
        visual_transport.discard_events(session["visual_session_id"], _GUIDE_EVENT_TYPES)
        event = _enqueue_step(session, guide, 1)
        if not event:
            return "invalid_device", "The selected Quest session is no longer active", None
        session["last_step_event_id"] = event["id"]
        state = _load_state()
        for existing in state["sessions"].values():
            if (
                existing.get("device_id") == session["device_id"]
                and existing.get("status") not in {"completed", "cancelled", "superseded"}
            ):
                existing["status"] = "superseded"
                existing["updated_utc"] = _now()
        state["sessions"][session_id] = session
        _save_state(state)
    log.info(
        "Assistant Visual Guide started: session_id=%s step=1/%d event_id=%s",
        session_id,
        guide["total_steps"],
        event["id"],
    )
    _log_guide_identity(session_id, guide)
    return "ok", "Assistant Visual Guide started", _public_session(session, guide)


def get_session(session_id):
    with _lock:
        session = _load_state()["sessions"].get(session_id)
        return _public_session(session) if session else None


def advance(session_id, device_id, expected_step, request_id):
    log.info(
        "Visual Guide next requested: session_id=%s device_id=%s expected_step=%s request_id=%s",
        session_id,
        device_id,
        expected_step,
        request_id,
    )
    request_id = (request_id or "").strip()
    if not request_id:
        return "invalid_request", "request_id is required", None
    with _lock:
        state = _load_state()
        session = state["sessions"].get(session_id)
        if not session:
            return "not_found", "Visual Guide session not found", None
        if session.get("device_id") != (device_id or "").strip():
            return "wrong_device", "This Visual Guide belongs to another device", None
        remembered = session.get("processed_requests", {}).get(request_id)
        if remembered:
            return "ok", "Duplicate Next request ignored", _public_session(session)
        if session.get("status") == "answering_query":
            return "conflict", "Finish the active query before requesting Next", _public_session(session)
        if session.get("status") != "active":
            return "conflict", f"Visual Guide is {session.get('status')}", _public_session(session)
        if int(expected_step) != int(session.get("current_step", 0)):
            return "stale_step", "The supplied step does not match the server step", _public_session(session)

        guide = _guide_for_session(session)
        next_step = int(session["current_step"]) + 1
        if next_step > guide["total_steps"]:
            event = _enqueue_complete(session, guide)
            if not event:
                return "invalid_device", "Quest session disconnected", _public_session(session, guide)
            session["status"] = "completed"
            session["completed_utc"] = _now()
            result = {"status": "completed", "event_id": event["id"]}
        else:
            event = _enqueue_step(session, guide, next_step)
            if not event:
                return "invalid_device", "Quest session disconnected", _public_session(session, guide)
            session["current_step"] = next_step
            session["last_step_event_id"] = event["id"]
            result = {"status": "active", "step_number": next_step, "event_id": event["id"]}
        session["updated_utc"] = _now()
        _remember_request(session, request_id, "next", result)
        _save_state(state)
        log.info(
            "Visual Guide next processed: session_id=%s status=%s current_step=%s event_id=%s",
            session_id,
            result["status"],
            session.get("current_step"),
            result["event_id"],
        )
        return "ok", "Next step queued", _public_session(session, guide)


def begin_query(session_id, device_id, expected_step, request_id, question):
    log.info(
        "Visual Guide query requested: session_id=%s device_id=%s expected_step=%s request_id=%s question=%r",
        session_id,
        device_id,
        expected_step,
        request_id,
        question,
    )
    request_id = (request_id or "").strip()
    question = (question or "").strip()
    if not request_id or not question:
        return "invalid_request", "request_id and question are required", None, False
    with _lock:
        state = _load_state()
        session = state["sessions"].get(session_id)
        if not session:
            return "not_found", "Visual Guide session not found", None, False
        if session.get("device_id") != (device_id or "").strip():
            return "wrong_device", "This Visual Guide belongs to another device", None, False
        remembered = session.get("processed_requests", {}).get(request_id)
        if remembered and remembered.get("action") == "query":
            duplicate_session = _public_session(session)
            if not duplicate_session.get("pending_query"):
                remembered_result = copy.deepcopy(remembered.get("result") or {})
                duplicate_session["pending_query"] = {
                    "query_id": remembered_result.get("query_id"),
                    "step_number": remembered_result.get("step_number"),
                    "resume_step": remembered_result.get("resume_step"),
                    "answer": remembered_result.get("answer"),
                }
            return "ok", "Duplicate query request", duplicate_session, True
        if session.get("status") == "answering_query":
            return "conflict", "Another query is already active", _public_session(session), False
        if session.get("status") != "active":
            return "conflict", f"Visual Guide is {session.get('status')}", _public_session(session), False
        if int(expected_step) != int(session.get("current_step", 0)):
            return "stale_step", "The supplied step does not match the server step", _public_session(session), False

        guide = _guide_for_session(session)
        query_id = "guide-query-" + uuid.uuid4().hex
        resume_step = int(session["current_step"]) + 1
        if resume_step > guide["total_steps"]:
            resume_step = None
        session["status"] = "answering_query"
        session["pending_query"] = {
            "query_id": query_id,
            "request_id": request_id,
            "question": question,
            "step_number": int(session["current_step"]),
            "resume_step": resume_step,
            "answer": None,
            "started_utc": _now(),
        }
        session["updated_utc"] = _now()
        _remember_request(session, request_id, "query", {
            "query_id": query_id,
            "step_number": int(session["current_step"]),
            "resume_step": resume_step,
            "answer": None,
        })
        _save_state(state)
        log.info(
            "Visual Guide paused for query: session_id=%s query_id=%s step=%s resume_step=%s",
            session_id,
            query_id,
            session["current_step"],
            resume_step,
        )
        return "ok", "Guide paused for query", _public_session(session, guide), False


def record_query_answer(session_id, query_id, answer):
    with _lock:
        state = _load_state()
        session = state["sessions"].get(session_id)
        pending = session.get("pending_query") if session else None
        if not pending or pending.get("query_id") != query_id:
            return False
        pending["answer"] = copy.deepcopy(answer)
        request_id = pending.get("request_id")
        remembered = session.get("processed_requests", {}).get(request_id)
        if remembered and remembered.get("action") == "query":
            remembered.setdefault("result", {})["answer"] = copy.deepcopy(answer)
        session["updated_utc"] = _now()
        _save_state(state)
        log.info(
            "Visual Guide query answer recorded: session_id=%s query_id=%s answer_json=%s",
            session_id,
            query_id,
            _safe_json_for_log(answer),
        )
        return True


def cancel_query(session_id, query_id):
    with _lock:
        state = _load_state()
        session = state["sessions"].get(session_id)
        pending = session.get("pending_query") if session else None
        if not pending or pending.get("query_id") != query_id:
            return False
        session["pending_query"] = None
        session["status"] = "active"
        session["updated_utc"] = _now()
        _save_state(state)
        log.warning("Visual Guide query cancelled after failure: session_id=%s query_id=%s", session_id, query_id)
        return True


def complete_query(session_id, device_id, query_id, request_id):
    log.info(
        "Visual Guide query completion requested: session_id=%s query_id=%s request_id=%s",
        session_id,
        query_id,
        request_id,
    )
    request_id = (request_id or "").strip()
    if not request_id:
        return "invalid_request", "request_id is required", None
    with _lock:
        state = _load_state()
        session = state["sessions"].get(session_id)
        if not session:
            return "not_found", "Visual Guide session not found", None
        if session.get("device_id") != (device_id or "").strip():
            return "wrong_device", "This Visual Guide belongs to another device", None
        remembered = session.get("processed_requests", {}).get(request_id)
        if remembered:
            return "ok", "Duplicate query completion ignored", _public_session(session)
        pending = session.get("pending_query")
        if session.get("status") != "answering_query" or not pending:
            return "conflict", "No query is awaiting completion", _public_session(session)
        if pending.get("query_id") != (query_id or "").strip():
            return "conflict", "query_id does not match the active query", _public_session(session)

        guide = _guide_for_session(session)
        resume_step = pending.get("resume_step")
        if resume_step is None:
            event = _enqueue_complete(session, guide)
            if not event:
                return "invalid_device", "Quest session disconnected", _public_session(session, guide)
            session["status"] = "completed"
            session["completed_utc"] = _now()
            result = {"status": "completed", "event_id": event["id"]}
        else:
            event = _enqueue_step(session, guide, int(resume_step))
            if not event:
                return "invalid_device", "Quest session disconnected", _public_session(session, guide)
            session["current_step"] = int(resume_step)
            session["last_step_event_id"] = event["id"]
            session["status"] = "active"
            result = {"status": "active", "step_number": int(resume_step), "event_id": event["id"]}
        session["pending_query"] = None
        session["updated_utc"] = _now()
        _remember_request(session, request_id, "query_complete", result)
        _save_state(state)
        log.info(
            "Visual Guide resumed after query: session_id=%s status=%s current_step=%s event_id=%s",
            session_id,
            result["status"],
            session.get("current_step"),
            result["event_id"],
        )
        return "ok", "Guide resumed after query", _public_session(session, guide)


def rebind_device_session(device_id, visual_session_id):
    """Move unfinished guides to a replacement Unity session after reconnect."""
    rebound = []
    with _lock:
        state = _load_state()
        visual_transport.discard_events(visual_session_id, _GUIDE_EVENT_TYPES)
        for session in state["sessions"].values():
            if session.get("device_id") != (device_id or "").strip():
                continue
            if session.get("status") not in {"active", "answering_query"}:
                continue
            session["visual_session_id"] = visual_session_id
            guide = _guide_for_session(session)
            if session["status"] == "active":
                event = _enqueue_step(session, guide, int(session["current_step"]), recovered=True)
            else:
                pending = session.get("pending_query") or {}
                event = visual_transport.enqueue_event(
                    visual_session_id,
                    "visual_guide_query_answer",
                    {
                        "visual_guide_session_id": session["visual_guide_session_id"],
                        "query_id": pending.get("query_id"),
                        "step_number": pending.get("step_number"),
                        "resume_step": pending.get("resume_step"),
                        "answer": pending.get("answer"),
                        "recovered": True,
                    },
                )
            if event:
                session["updated_utc"] = _now()
                rebound.append(session["visual_guide_session_id"])
        if rebound:
            _save_state(state)
            log.info(
                "Visual Guide sessions rebound after reconnect: device_id=%s visual_session_id=%s sessions=%s",
                device_id,
                visual_session_id,
                rebound,
            )
    return rebound


def reset_for_tests():
    with _lock:
        if STATE_FILE.exists():
            STATE_FILE.unlink()
