"""Persistent Unity/Quest visual sessions and cursor-based event queues."""

from file_safety import validate_existing
import json
import logging
import tempfile
import threading
import uuid
from datetime import datetime, timezone
from storage_resolver import path as storage_path
from pathlib import Path

import maintenance_schedule
import subsystem_walkthrough


log = logging.getLogger("visual_transport")
PROJECT_ROOT = Path(__file__).resolve().parent.parent
STATE_FILE = storage_path('visual_transport')
ACTIVE_SESSION_TTL_SECONDS = 120
# ``native-adb-reverse`` is the production Quest Gateway label.  The two old
# values remain accepted only so an already-installed milestone APK can be
# migrated without losing its active guide state.
USB_TRANSPORTS = frozenset({"native-adb-reverse", "usb-reverse", "webusb-reverse"})
_lock = threading.RLock()


def _safe_json_for_log(payload, indent=None):
    """Keep event diagnostics readable without writing base64 audio to disk."""
    def sanitize(value):
        if isinstance(value, dict):
            result = {}
            for key, item in value.items():
                if key == "audio_base64":
                    audio = item or ""
                    result[key] = f"<omitted base64: {len(audio)} characters>"
                else:
                    result[key] = sanitize(item)
            return result
        if isinstance(value, list):
            return [sanitize(item) for item in value]
        return value

    return json.dumps(
        sanitize(payload),
        ensure_ascii=False,
        default=str,
        sort_keys=True,
        indent=indent,
    )


def _visual_guide_step_json(event):
    """Return a compact nested view of the single step sent to Quest."""
    return _safe_json_for_log({
        "event": {
            "event_id": event.get("id"),
            "sequence": event.get("sequence"),
        },
        "session": {
            "visual_guide_session_id": event.get("visual_guide_session_id"),
            "guide_id": event.get("guide_id"),
            "fault_id": event.get("fault_id"),
        },
        "step": {
            "current_step": event.get("step_number"),
            "total_steps": event.get("total_steps"),
            "title": event.get("title"),
            "instruction": event.get("instruction"),
            "language": event.get("language"),
            "machine": event.get("machine"),
            "part": event.get("part"),
            "action": event.get("action"),
            "animation_id": event.get("animation_id"),
            "recovered": bool(event.get("recovered", False)),
        },
        "audio": {
            "available": bool(event.get("audio_available", False)),
            "audio_id": event.get("audio_id"),
            "format": event.get("audio_format"),
        },
    })


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _is_recent_session(session):
    if not session.get("active", True):
        return False
    try:
        last_seen = datetime.fromisoformat(session.get("last_seen_utc", ""))
        if last_seen.tzinfo is None:
            last_seen = last_seen.replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        return False
    age_seconds = (datetime.now(timezone.utc) - last_seen).total_seconds()
    return 0 <= age_seconds <= ACTIVE_SESSION_TTL_SECONDS


def _empty():
    return {"sessions": {}, "events": {}}


def _load():
    if not STATE_FILE.exists():
        return _empty()
    try:
        with open(STATE_FILE, "r", encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, json.JSONDecodeError):
        log.exception("Visual transport state could not be loaded from %s; using empty state.", STATE_FILE)
        return _empty()
    if not isinstance(data, dict):
        log.error("Visual transport state has an invalid JSON structure: file=%s", STATE_FILE)
        return _empty()
    return {
        "sessions": data.get("sessions") if isinstance(data.get("sessions"), dict) else {},
        "events": data.get("events") if isinstance(data.get("events"), dict) else {},
    }


def _save(data):
    validate_existing(STATE_FILE, {"sessions": dict, "events": dict})
    STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        mode="w", encoding="utf-8", dir=STATE_FILE.parent,
        prefix="visual_transport_", suffix=".tmp", delete=False,
    ) as temporary:
        json.dump(data, temporary, indent=2, ensure_ascii=False)
        temporary.write("\n")
        temporary_path = Path(temporary.name)
    temporary_path.replace(STATE_FILE)


def open_session(device_id, app_version="", transport=""):
    device_id = (device_id or "").strip()
    transport = (transport or "").strip().lower()
    if not device_id or transport not in USB_TRANSPORTS:
        log.warning(
            "Visual session rejected: device_id=%s app_version=%s transport=%s",
            device_id,
            app_version,
            transport,
        )
        return None
    with _lock:
        data = _load()
        prior = next(
            (session for session in data["sessions"].values()
             if session.get("device_id") == device_id and session.get("active", True)),
            None,
        )
        session_id = "session-" + uuid.uuid4().hex
        prior_events = []
        next_sequence = 1
        selected_machine = None
        if prior:
            prior["active"] = False
            prior["replaced_by"] = session_id
            prior_events = data["events"].pop(prior["session_id"], [])
            next_sequence = int(prior.get("next_sequence", len(prior_events) + 1))
            selected_machine = prior.get("machine_id")
        session = {
            "session_id": session_id,
            "device_id": device_id,
            "app_version": (app_version or "").strip(),
            "transport": transport,
            "machine_id": selected_machine,
            "last_seen_utc": _now(),
            "next_sequence": next_sequence,
            "active": True,
        }
        data["sessions"][session_id] = session
        data["events"][session_id] = prior_events
        _save(data)
    log.info(
        "Visual session opened: session_id=%s device_id=%s app_version=%s transport=%s preserved_events=%d",
        session_id,
        device_id,
        session["app_version"],
        transport,
        len(prior_events),
    )
    return session


def _valid_session(data, device_id, session_id):
    session = data["sessions"].get(session_id)
    return (
        session
        if session and session.get("active", True) and session.get("device_id") == device_id
        else None
    )


def enqueue_event(session_id, event_type, payload):
    with _lock:
        data = _load()
        session = data["sessions"].get(session_id)
        if not session or not session.get("active", True):
            log.warning("Visual event queue rejected: session_id=%s event_type=%s reason=inactive_session", session_id, event_type)
            return None
        sequence = int(session.get("next_sequence", 1))
        event = {
            "type": event_type,
            "id": f"event-{uuid.uuid4().hex}",
            "sequence": sequence,
            **payload,
            "created_utc": _now(),
        }
        data["events"].setdefault(session_id, []).append(event)
        session["next_sequence"] = sequence + 1
        session["last_seen_utc"] = _now()
        _save(data)
        if event_type == "visual_guide_step":
            log.info(
                "Visual Guide step queued: visual_session_id=%s guide_session_id=%s step=%s/%s event_id=%s sequence=%d",
                session_id,
                event.get("visual_guide_session_id"),
                event.get("step_number"),
                event.get("total_steps"),
                event["id"],
                sequence,
            )
        elif event_type == "ai_response":
            log.info(
                "Mixed-reality AI response queued: session_id=%s event_id=%s sequence=%d animation_mode=%s",
                session_id,
                event["id"],
                sequence,
                (event.get("animation_details") or {}).get("mode", "none"),
            )
        else:
            log.info(
                "Visual event queued: session_id=%s event_type=%s event_id=%s sequence=%d event_json=%s",
                session_id,
                event_type,
                event["id"],
                sequence,
                _safe_json_for_log(event),
            )
        return event


def discard_events(session_id, event_types):
    """Remove queued events of selected types without rewinding sequence IDs.

    Visual Guide recovery uses this to replace historical step events with one
    authoritative recovered step. Other event families remain untouched.
    """
    selected = {str(item) for item in (event_types or []) if item}
    if not selected:
        return 0
    with _lock:
        data = _load()
        if session_id not in data["sessions"]:
            return 0
        existing = data["events"].get(session_id, [])
        retained = [event for event in existing if event.get("type") not in selected]
        removed = len(existing) - len(retained)
        if removed:
            data["events"][session_id] = retained
            _save(data)
        return removed


def get_events(device_id, session_id, cursor):
    try:
        cursor_number = max(0, int(cursor or 0))
    except (TypeError, ValueError):
        cursor_number = 0
    with _lock:
        data = _load()
        session = _valid_session(data, device_id, session_id)
        if not session:
            log.warning(
                "Visual event delivery rejected: device_id=%s session_id=%s cursor=%s reason=invalid_session",
                device_id,
                session_id,
                cursor,
            )
            return None
        session["last_seen_utc"] = _now()
        events = [
            event for event in data["events"].get(session_id, [])
            if int(event.get("sequence", 0)) > cursor_number
        ]
        new_cursor = max(
            [cursor_number] + [int(event.get("sequence", 0)) for event in events]
        )
        _save(data)
    delivery = {"cursor": str(new_cursor), "events": events}
    if events:
        guide_steps = [event for event in events if event.get("type") == "visual_guide_step"]
        for event in guide_steps:
            log.info(
                "Visual Guide step sent to Quest: device_id=%s visual_session_id=%s step_json=%s",
                device_id,
                session_id,
                _visual_guide_step_json(event),
            )
        ai_responses = [event for event in events if event.get("type") == "ai_response"]
        for event in ai_responses:
            log.info(
                "MIXED REALITY RESPONSE SENT\n"
                "  device_id: %s\n"
                "  session_id: %s\n"
                "  event_id: %s\n"
                "  sequence: %s\n"
                "  sent_json:\n%s",
                device_id,
                session_id,
                event.get("id"),
                event.get("sequence"),
                _safe_json_for_log(event, indent=2),
            )
        other_events = [
            event for event in events
            if event.get("type") not in {"visual_guide_step", "ai_response"}
        ]
        if other_events:
            log.info(
                "Visual JSON bundle delivered: device_id=%s session_id=%s cursor=%s event_count=%d delivery_json=%s",
                device_id,
                session_id,
                delivery["cursor"],
                len(other_events),
                _safe_json_for_log({"cursor": delivery["cursor"], "events": other_events}),
            )
    return delivery


def list_active_sessions():
    with _lock:
        data = _load()
        sessions = [
            {
                "session_id": session["session_id"],
                "device_id": session["device_id"],
                "app_version": session.get("app_version", ""),
                "transport": session.get("transport", ""),
                "machine_id": session.get("machine_id"),
                "last_seen_utc": session.get("last_seen_utc"),
            }
            for session in data["sessions"].values()
            if _is_recent_session(session)
            and session.get("transport", "").strip().lower() in USB_TRANSPORTS
        ]
    return sorted(sessions, key=lambda item: item.get("last_seen_utc") or "", reverse=True)


def build_machine_report(marker_id):
    code = (marker_id or "").strip().upper()
    subsystem = subsystem_walkthrough.get_subsystem(code)
    if not subsystem:
        return None
    schedule = maintenance_schedule.get_schedule()
    all_tasks = [task for task in schedule["tasks"] if task.get("subsystem") == code]
    activities = [
        {
            "id": task["key"],
            "title": task["task_name"],
            "description": task.get("description", ""),
            "frequency": task["frequency"],
            "status": task.get("status", "not_initialized"),
            "last_completed": task.get("last_completed"),
            "due_date": task.get("next_due"),
            "days_until_due": task.get("days_until_due"),
            "duration_minutes": task.get("duration_minutes"),
            "tools_required": task.get("tools_required", []),
        }
        for task in all_tasks
        if task.get("status") in {"overdue", "due_today", "due_soon"}
    ]
    overdue = sum(item["status"] == "overdue" for item in activities)
    due_today = sum(item["status"] == "due_today" for item in activities)
    due_soon = sum(item["status"] == "due_soon" for item in activities)
    if overdue:
        report_status = "overdue"
        report_text = f"{overdue} maintenance activit{'y' if overdue == 1 else 'ies'} overdue"
    elif due_today:
        report_status = "due"
        report_text = f"{due_today} maintenance activit{'y' if due_today == 1 else 'ies'} due today"
    elif due_soon:
        report_status = "scheduled"
        report_text = f"{due_soon} maintenance activit{'y' if due_soon == 1 else 'ies'} due within 7 days"
    elif not schedule["initialized"]:
        report_status = "not_initialized"
        report_text = "Maintenance reminder dates have not been initialized"
    else:
        report_status = "clear"
        report_text = "No maintenance activity due within 7 days"
    return {
        "marker_id": code,
        "machine_id": code,
        "machine_name": subsystem.get("full_name", code),
        "subsystem_description": subsystem.get("description", ""),
        "report_status": report_status,
        "report_text": report_text,
        "has_due_today": due_today > 0,
        "has_scheduled_today": due_today > 0,
        "has_overdue": overdue > 0,
        "schedule_initialized": schedule["initialized"],
        "activities": activities,
        "startup_procedure": subsystem.get("startup_procedure") or {},
        "maintenance_schedule": subsystem.get("maintenance_tasks") or {},
    }


def scan(device_id, session_id, marker_id):
    report = build_machine_report(marker_id)
    if report is None:
        return "unknown_marker", None
    with _lock:
        data = _load()
        session = _valid_session(data, device_id, session_id)
        if not session:
            return "invalid_session", None
        session["machine_id"] = report["machine_id"]
        session["last_seen_utc"] = _now()
        _save(data)
    event = enqueue_event(session_id, "machine_report", report)
    return "ok", event
