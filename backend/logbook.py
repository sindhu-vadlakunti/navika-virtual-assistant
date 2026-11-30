"""
Maintenance logbook: SER / DATE OCCURRED / DEFECT / SHIP NAME / CAUSE /
ACTION TAKEN / UNDERTAKEN BY / DART NO / SPARES USED / TAKEN ON HAND /
COMPLETED ON / REMARKS rows, plus a monthly
brought-forward/occurred/rectified/outstanding summary computed from those
rows.

A row is created automatically whenever a question matches a known fault
(see auto_log_fault, called from rag_server.handle_question). DEFECT,
ACTION TAKEN, CAUSE, and SPARES USED are all pre-filled from data already
on hand server-side (the fault's procedure text, its alarm, and any
spare_parts_catalog.json part names the procedure mentions). Only
DART NO. and UNDERTAKEN BY are left blank -- an admin fills those in
afterwards via update_entry, or Unity supplies them via acknowledge.

Read access (list_entries/get_summary) is open, matching /ask. Mutations
(add/update/delete) require an admin session -- rag_server.py's
require_admin_session dependency verifies the caller once at the API
boundary (see sessions.py) and passes down the already-verified username,
so these functions no longer re-check a password themselves.
"""

from file_safety import validate_existing
import json
import re
import logging
import tempfile
import threading
from datetime import date, datetime, timedelta
from storage_resolver import path as storage_path
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
LOGBOOK_FILE = storage_path('logbook')
log = logging.getLogger("logbook")

# rag_server's routes are plain `def`s, so FastAPI runs each request in its
# own worker thread -- two of them (e.g. an admin's delete and the list
# view's own enrich-on-read pass, see enrich_ai_drafts) can genuinely
# overlap. Without this lock, both could _load() the same on-disk snapshot
# before either _save()s, and whichever finishes last would silently
# overwrite the other's change -- a deleted (or added/edited) row could
# reappear on the very next read, and stay reappeared through a server
# restart, because the file itself was never actually updated. Every
# function below that reads-modifies-writes LOGBOOK_FILE holds this for the
# whole cycle so the two can no longer interleave.
_LOCK = threading.Lock()

ENTRY_FIELDS = [
    "date_occurred", "defect", "cause", "action_taken", "undertaken_by",
    "dart_no", "spares_used", "taken_on_hand", "completed_on", "remarks",
    "video",
]

# These fields extend a record without invalidating the legacy Logbook JSON.
# ``spares_used`` remains a short, searchable summary; ``parts`` carries the
# traceable replacement/consumption lines that a technician actually records.
# ``source`` distinguishes a row logged live (the default) from one brought
# in through import_historical_defects -- see _source() and that function.
STRUCTURED_TEXT_FIELDS = [
    "ship_name", "asset_name", "asset_id", "asset_serial", "asset_location", "reported_by",
    "work_status", "diagnosis", "actual_work", "verification_test",
    "verification_result", "verified_by", "follow_up_date", "work_started_at",
    "work_ended_at", "guidance_source", "source",
]


def _empty_logbook():
    # Completed maintenance rows are also mirrored from the recurring
    # schedule.  Keep a small deletion tombstone list so reconciliation does
    # not silently recreate a row an admin intentionally removed.
    return {"entries": [], "next_ser": 1, "deleted_maintenance": []}


def _normalize_data(data):
    """Repair valid JSON with missing/legacy logbook fields in memory."""
    if not isinstance(data, dict):
        log.warning("Logbook root must be an object; treating it as empty.")
        return _empty_logbook()

    entries = data.get("entries")
    if not isinstance(entries, list):
        log.warning("Logbook has no valid 'entries' array; initializing it empty.")
        entries = []

    highest_ser = 0
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        try:
            highest_ser = max(highest_ser, int(entry.get("ser", 0)))
        except (TypeError, ValueError):
            continue

    next_ser = data.get("next_ser")
    if not isinstance(next_ser, int) or next_ser <= highest_ser:
        next_ser = highest_ser + 1

    deleted_maintenance = data.get("deleted_maintenance")
    if not isinstance(deleted_maintenance, list):
        deleted_maintenance = []
    # Identities are deliberately compact strings (task key + completed date)
    # so old JSON remains readable and malformed values cannot affect lookup.
    deleted_maintenance = [
        str(identity).strip()
        for identity in deleted_maintenance
        if str(identity).strip()
    ][-5000:]

    return {
        "entries": entries,
        "next_ser": max(next_ser, 1),
        "deleted_maintenance": deleted_maintenance,
    }


def _load():
    if not LOGBOOK_FILE.exists():
        return _empty_logbook()
    with open(LOGBOOK_FILE, "r", encoding="utf-8") as f:
        return _normalize_data(json.load(f))


def _save(data):
    validate_existing(LOGBOOK_FILE, {"entries": list})
    LOGBOOK_FILE.parent.mkdir(parents=True, exist_ok=True)
    # The web logbook polls while Unity may update an entry. Replace an entire
    # completed temporary file atomically so readers never see partial JSON.
    with tempfile.NamedTemporaryFile(
        mode="w",
        encoding="utf-8",
        dir=LOGBOOK_FILE.parent,
        prefix="logbook_",
        suffix=".tmp",
        delete=False,
    ) as temporary:
        json.dump(data, temporary, indent=2, ensure_ascii=False)
        temporary.write("\n")
        temporary_path = Path(temporary.name)
    temporary_path.replace(LOGBOOK_FILE)


def _next_ser(data):
    n = data.get("next_ser", 1)
    data["next_ser"] = n + 1
    return f"{n:02d}"


def _normalize_parts(raw_parts):
    """Keep part lines compact, safe and consistently shaped on disk."""
    if not isinstance(raw_parts, list):
        return []
    parts = []
    for raw in raw_parts[:40]:
        if not isinstance(raw, dict):
            continue
        part = {
            "part_id": str(raw.get("part_id") or "").strip(),
            "name": str(raw.get("name") or "").strip(),
            "quantity": str(raw.get("quantity") or "").strip(),
            "action": str(raw.get("action") or "Used").strip(),
            "source": str(raw.get("source") or "").strip(),
            "old_part_condition": str(raw.get("old_part_condition") or "").strip(),
        }
        if part["part_id"] or part["name"]:
            parts.append(part)
    return parts


def _parts_summary(parts):
    return "; ".join(
        " · ".join(filter(None, [
            f"{part['quantity']}×" if part.get("quantity") else "",
            part.get("name") or part.get("part_id"),
            f"({part['part_id']})" if part.get("part_id") and part.get("name") else "",
            part.get("action"),
        ]))
        for part in parts
    )


def _normalize_recommended_parts(raw_parts):
    """Store parts NAVIKA suggested without representing them as used."""
    if not isinstance(raw_parts, list):
        return []
    recommendations = []
    seen = set()
    for raw in raw_parts[:40]:
        if isinstance(raw, str):
            raw = {"name": raw}
        if not isinstance(raw, dict):
            continue
        item = {
            "part_id": str(raw.get("part_id") or raw.get("id") or "").strip(),
            "name": str(raw.get("name") or raw.get("item") or "").strip(),
            "recommended_qty": str(raw.get("recommended_qty") or raw.get("quantity") or "").strip(),
            "source": str(raw.get("source") or raw.get("location") or "").strip(),
            "criticality": str(raw.get("criticality") or "").strip(),
        }
        key = (item["part_id"].lower(), item["name"].lower())
        if (item["part_id"] or item["name"]) and key not in seen:
            seen.add(key)
            recommendations.append(item)
    return recommendations


def _apply_structured_fields(entry, fields):
    """Merge technician-confirmed repair information into one entry."""
    for field in STRUCTURED_TEXT_FIELDS:
        if field in fields and fields[field] is not None:
            entry[field] = str(fields[field]).strip()

    if "parts" in fields and fields["parts"] is not None:
        parts = _normalize_parts(fields["parts"])
        entry["parts"] = parts
        entry["no_parts_used"] = bool(fields.get("no_parts_used")) and not parts
        if parts:
            entry["spares_used"] = _parts_summary(parts)
    elif "no_parts_used" in fields and fields["no_parts_used"] is not None:
        entry["no_parts_used"] = bool(fields["no_parts_used"])

    if entry.get("no_parts_used"):
        entry["spares_used"] = ""
    if entry.get("actual_work"):
        # The compact legacy column should report what was actually done.
        entry["action_taken"] = entry["actual_work"]
    if entry.get("diagnosis"):
        entry["cause"] = entry["diagnosis"]
    record_type = str(fields.get("record_type") or "").strip().lower()
    if record_type in {"maintenance", "defect"}:
        entry["record_type"] = record_type


def auto_log_fault(fault_name, fault_id=None, procedure_text=None, related_alarm=None,
                    suggested_spares=None, asked_by=None, asset_id=None,
                    asset_name=None, question_text=None):
    """Creates a draft row the moment a question matches a known fault.
    action_taken, cause, spares_used, and undertaken_by are all pre-filled
    from data already on hand server-side (the procedure text, the alarm
    that flags this fault, any catalog part names the procedure mentions
    by name, and whichever logged-in user asked the question) -- no human
    input needed for those. dart_no still needs a human, either an admin
    editing later or Unity passing it along in the acknowledge call --
    nothing server-side has ever seen a DART/ticket number, so that one
    can't be inferred, only supplied.

    Idempotent for a still-open draft: asking about the same fault again
    while an earlier auto-logged row for it is still sitting unconfirmed
    (work_status starts with "Draft") refreshes that same row instead of
    appending another one. Without this, tapping an assistant quick-prompt
    (or just re-asking) repeatedly piled up near-identical draft rows --
    an admin deleting one of them then saw what looked like the exact same
    entry still sitting in the Logbook, because it was really a sibling
    duplicate, not the one they removed. A fault_id match only reuses a row
    that is still a draft; once a technician confirms it (or it's deleted),
    the next occurrence rightly starts a fresh record."""
    with _LOCK:
        data = _load()
        today = date.today().isoformat()
        if fault_id:
            existing = next((e for e in data["entries"] if (
                e.get("fault_id") == fault_id
                and str(e.get("work_status") or "").strip().lower().startswith("draft")
            )), None)
            if existing:
                existing["date_occurred"] = today
                existing["cause"] = (related_alarm or "").strip()
                existing["action_taken"] = (procedure_text or "").strip()
                existing["undertaken_by"] = (asked_by or existing.get("undertaken_by") or "").strip()
                existing["reported_by"] = (asked_by or existing.get("reported_by") or "").strip()
                existing["diagnosis"] = (related_alarm or fault_name or "").strip()
                existing["recommended_parts"] = _normalize_recommended_parts(suggested_spares)
                _save(data)
                return existing
        entry = {
            "ser": _next_ser(data),
            "record_type": "defect",
            "date_occurred": today,
            "defect": fault_name,
            "cause": (related_alarm or "").strip(),
            "action_taken": (procedure_text or "").strip(),
            "undertaken_by": (asked_by or "").strip(),
            "dart_no": "",
            # Suggested items are deliberately stored separately.  A procedure
            # can mention a spare without the technician using or replacing it.
            "spares_used": "",
            "taken_on_hand": "",
            "completed_on": "",
            "remarks": "Fault record awaiting technician inspection, work details, and verification.",
            "video": "",
            "fault_id": fault_id,
            "asset_name": (asset_name or "").strip(),
            "asset_id": (asset_id or "").strip(),
            "reported_by": (asked_by or "").strip(),
            "work_status": "Draft — technician confirmation needed",
            "diagnosis": (related_alarm or fault_name or "").strip(),
            "actual_work": "",
            "parts": [],
            "recommended_parts": _normalize_recommended_parts(suggested_spares),
            "no_parts_used": False,
            "verification_result": "Not verified",
            "guidance_source": "NAVIKA fixed-fault procedure",
            "source": "live",
        }
        data["entries"].append(entry)
        _save(data)
        return entry


def _assistant_key(title):
    return " ".join(re.sub(r"[^\w\s]", " ", str(title or "").casefold()).split())


def auto_log_procedure(title, procedure_text, record_type="maintenance", asked_by=None,
                       question_text=None, suggested_spares=None):
    """Creates a draft row when the Assistant answers a work question with steps.

    Known faults are logged by auto_log_fault. Every other procedure answer
    ("How to replace the DRC", "How do I switch off the system") is work a
    technician is about to do, so it gets the same kind of draft: maintenance,
    or defect when the question reports a problem. The steps are the
    Assistant's guidance, not proof of work -- the row stays a draft until a
    technician records the actual work and verification.

    Idempotent like auto_log_fault: re-asking the same work while its row is
    still an unconfirmed draft refreshes that row instead of adding another.
    """
    key = _assistant_key(title)
    if not key:
        return None
    record_type = record_type if record_type in ("maintenance", "defect") else "maintenance"
    with _LOCK:
        data = _load()
        today = date.today().isoformat()
        existing = next((e for e in data["entries"] if (
            e.get("assistant_key") == key
            and str(e.get("work_status") or "").strip().lower().startswith("draft")
        )), None)
        if existing:
            existing["date_occurred"] = today
            existing["record_type"] = record_type
            existing["action_taken"] = (procedure_text or "").strip()
            existing["undertaken_by"] = (asked_by or existing.get("undertaken_by") or "").strip()
            existing["reported_by"] = (asked_by or existing.get("reported_by") or "").strip()
            existing["question_text"] = (question_text or existing.get("question_text") or "").strip()
            existing["recommended_parts"] = _normalize_recommended_parts(suggested_spares)
            _save(data)
            return existing
        entry = {
            "ser": _next_ser(data),
            "record_type": record_type,
            "date_occurred": today,
            "defect": str(title).strip(),
            "cause": (question_text or "").strip() if record_type == "defect" else "",
            "action_taken": (procedure_text or "").strip(),
            "undertaken_by": (asked_by or "").strip(),
            "dart_no": "",
            "spares_used": "",
            "taken_on_hand": "",
            "completed_on": "",
            "remarks": "Assistant procedure record awaiting technician inspection, actual work done, parts used, and verification.",
            "video": "",
            "fault_id": None,
            "asset_name": "",
            "asset_id": "",
            "reported_by": (asked_by or "").strip(),
            "work_status": "Draft — technician confirmation needed",
            "diagnosis": "",
            "actual_work": "",
            "parts": [],
            "recommended_parts": _normalize_recommended_parts(suggested_spares),
            "no_parts_used": False,
            "verification_result": "Not verified",
            "guidance_source": "NAVIKA Assistant procedure",
            "question_text": (question_text or "").strip(),
            "assistant_key": key,
            "source": "live",
        }
        data["entries"].append(entry)
        _save(data)
        return entry


def ensure_maintenance_completion(task, completed_date=None, completed_by=None, next_due=None,
                                  completion_details=None):
    """Create one completed Logbook row for a Maintenance Center completion.

    The recurring schedule is the source of truth for *when* a task is due;
    this function gives technicians the corresponding completed-work record in
    Logbook.  The task key and completion date make the bridge idempotent, so
    retries and older schedule data can be reconciled safely.
    """
    if not isinstance(task, dict):
        return None, False
    task_key = str(task.get("key") or "").strip()
    completed = _parse_date(completed_date or task.get("last_completed"))
    if not task_key or completed is None:
        return None, False

    with _LOCK:
        data = _load()
        completed_iso = completed.isoformat()
        maintenance_identity = f"{task_key}|{completed_iso}"
        if maintenance_identity in set(data.get("deleted_maintenance") or []):
            # The schedule is still allowed to retain its historical event,
            # but an explicit Logbook deletion must remain durable when the
            # schedule is reconciled on the next read.
            return None, False
        existing = next((entry for entry in data["entries"] if (
            _record_type(entry) == "maintenance"
            and str(entry.get("maintenance_task_key") or "").strip() == task_key
            and str(entry.get("completed_on") or "").strip() == completed_iso
        )), None)
        if existing:
            if isinstance(completion_details, dict) and completion_details:
                _apply_structured_fields(existing, completion_details)
                _save(data)
            return dict(existing), False

        machine = str(task.get("subsystem_name") or task.get("subsystem") or "Machine").strip()
        frequency = str(task.get("frequency_label") or task.get("frequency") or "Scheduled").strip()
        task_name = str(task.get("task_name") or "Maintenance task").strip()
        next_due_value = str(next_due or task.get("next_due") or "").strip()
        entry = {
            "ser": _next_ser(data),
            "record_type": "maintenance",
            "maintenance_task_key": task_key,
            "date_occurred": completed_iso,
            "defect": task_name,
            "cause": f"Scheduled {frequency.lower()} maintenance for {machine}",
            "action_taken": str(task.get("description") or "Maintenance task completed through Maintenance Center").strip(),
            "undertaken_by": str(completed_by or task.get("last_completed_by") or "Not recorded").strip(),
            "dart_no": "",
            "spares_used": "",
            "taken_on_hand": completed_iso,
            "completed_on": completed_iso,
            "remarks": f"Completed through Maintenance Center{f'. Next due: {next_due_value}' if next_due_value else ''}",
            "video": "",
            "fault_id": None,
            "work_status": "Completed",
            "actual_work": "",
            "parts": [],
            "no_parts_used": False,
            "verification_result": "Not recorded",
            "source": "live",
        }
        if isinstance(completion_details, dict):
            _apply_structured_fields(entry, completion_details)
        data["entries"].append(entry)
        _save(data)
        return dict(entry), True


def _record_type(entry):
    """Classify legacy rows without changing the saved logbook file.

    Faults created while answering an assistant question already carry a
    fault_id (and older rows have the auto-log remark).  Technician-created
    rows are maintenance records.  Keeping this compatibility rule here
    makes existing installations immediately show the correct split.
    """
    explicit_type = str(entry.get("record_type") or "").strip().lower()
    if explicit_type in {"maintenance", "defect"}:
        return explicit_type
    if entry.get("fault_id") or str(entry.get("remarks") or "").strip().lower().startswith("auto-logged from assistant query"):
        return "defect"
    return "maintenance"


def enrich_ai_drafts(fault_catalog, recommended_parts_for_procedure):
    """Fill older AI drafts with catalogue facts without inventing field work."""
    if not isinstance(fault_catalog, list):
        return False
    faults = {
        str(fault.get("fault_id") or "").strip(): fault
        for fault in fault_catalog
        if isinstance(fault, dict) and fault.get("fault_id")
    }
    with _LOCK:
        data = _load()
        changed = False
        for entry in data["entries"]:
            if not isinstance(entry, dict) or not entry.get("fault_id"):
                continue
            fault = faults.get(str(entry.get("fault_id") or "").strip())
            if not fault:
                continue
            code = str(fault.get("subsystem") or "").strip().upper()
            if not entry.get("asset_id") and code:
                entry["asset_id"] = code
                changed = True
            if not entry.get("asset_name") and (fault.get("subsystem_full") or code):
                entry["asset_name"] = str(fault.get("subsystem_full") or code).strip()
                changed = True
            if not entry.get("reported_by") and entry.get("undertaken_by"):
                entry["reported_by"] = str(entry["undertaken_by"]).strip()
                changed = True
            if not entry.get("diagnosis"):
                entry["diagnosis"] = str(fault.get("related_alarm") or fault.get("fault_name") or "").strip()
                changed = True
            if not entry.get("guidance_source"):
                entry["guidance_source"] = "NAVIKA fixed-fault procedure"
                changed = True
            if (
                entry.get("completed_on")
                and not entry.get("actual_work")
                and str(entry.get("work_status") or "").lower().startswith("draft")
            ):
                # Older web clients could mark an AI draft resolved with one
                # click. Restore the truthful draft state until work is recorded.
                entry["completed_on"] = ""
                entry["work_status"] = "Resolution reported — work details required"
                changed = True
            if not isinstance(entry.get("recommended_parts"), list):
                try:
                    recommendations = recommended_parts_for_procedure(
                        str(fault.get("fixed_answer") or entry.get("action_taken") or "")
                    )
                except Exception:
                    log.exception("Could not enrich recommended parts for record %s", entry.get("ser"))
                    recommendations = []
                entry["recommended_parts"] = _normalize_recommended_parts(recommendations)
                changed = True
        if changed:
            _save(data)
        return changed


def list_entries(record_type=None):
    data = _load()
    requested_type = str(record_type or "").strip().lower()
    entries = []
    for entry in data["entries"]:
        item = dict(entry)
        # Legacy query metadata is not part of the operational history API.
        item.pop("ai_question", None)
        remarks = str(entry.get("remarks") or "")
        is_guidance_record = bool(entry.get("guidance_source")) or remarks.lower().startswith((
            "auto-logged from assistant query", "draft created from a grounded navika assistant procedure"
        ))
        if is_guidance_record:
            # Retain legacy data on disk, while exposing technician work rather
            # than an unconfirmed Assistant answer as the operational action.
            item["action_taken"] = entry.get("actual_work") or ""
            if entry.get("ai_question") == entry.get("cause") or remarks.lower().startswith("draft created from a grounded"):
                item["cause"] = entry.get("diagnosis") or ""
            if remarks.lower().startswith(("auto-logged from assistant query", "draft created from a grounded")):
                item["remarks"] = "Work record awaiting technician inspection, actual work, parts used, and verification."
        item["record_type"] = _record_type(entry)
        # Entries saved before "source" existed have no such key at all --
        # they were all live-logged, so default to that rather than leaving
        # it missing.
        item["source"] = entry.get("source") or "live"
        if requested_type in {"maintenance", "defect"} and item["record_type"] != requested_type:
            continue
        entries.append(item)
    return sorted(entries, key=lambda e: e["ser"])


def get_defect_history(search="", status="all"):
    """Return a read-only history view derived from the maintenance logbook.

    The history deliberately has no independent file or mutation path. A
    technician therefore sees the same record whether they open Logbook or
    investigate an earlier defect.
    """
    query = (search or "").strip().lower()
    requested_status = (status or "all").strip().lower()
    all_entries = list_entries("defect")

    def item_status(entry):
        return "fixed" if _parse_date(entry.get("completed_on")) else "open"

    names = {}
    for entry in all_entries:
        name = (entry.get("defect") or "Unnamed defect").strip().lower()
        names[name] = names.get(name, 0) + 1

    def matches(entry):
        current_status = item_status(entry)
        if requested_status == "open" and current_status != "open":
            return False
        if requested_status == "fixed" and current_status != "fixed":
            return False
        if requested_status == "spares" and not (entry.get("spares_used") or "").strip():
            return False
        if not query:
            return True
        haystack = " ".join(str(entry.get(field) or "") for field in (
            "ser", "defect", "cause", "action_taken", "spares_used", "undertaken_by", "remarks",
        )).lower()
        return query in haystack

    entries = []
    for entry in all_entries:
        if not matches(entry):
            continue
        item = dict(entry)
        item["status"] = item_status(entry)
        name = (entry.get("defect") or "Unnamed defect").strip().lower()
        item["is_repeat"] = names.get(name, 0) > 1
        entries.append(item)

    entries.sort(key=lambda item: (_parse_date(item.get("date_occurred")) or date.min, int(item.get("ser") or 0)), reverse=True)
    month_counts = {}
    for entry in all_entries:
        occurred = _parse_date(entry.get("date_occurred"))
        if not occurred:
            continue
        key = occurred.strftime("%Y-%m")
        month_counts[key] = month_counts.get(key, 0) + 1
    trend = [
        {"month": key, "count": month_counts[key]}
        for key in sorted(month_counts.keys())[-6:]
    ]
    return {
        "entries": entries,
        "summary": {
            "total": len(all_entries),
            "open": sum(item_status(entry) == "open" for entry in all_entries),
            "fixed": sum(item_status(entry) == "fixed" for entry in all_entries),
            "repeat": sum(count > 1 for count in names.values()),
        },
        "trend": trend,
    }


def add_entry(admin_username, fields):
    """Admin manually adds a full logbook row. admin_username is already a
    verified admin identity (checked by the caller's session dependency).
    Returns (success, message, entry)."""
    if not (fields.get("defect") or "").strip():
        return False, "Defect description is required", None

    with _LOCK:
        data = _load()
        record_type = str(fields.get("record_type") or "maintenance").strip().lower()
        entry = {
            "ser": _next_ser(data), "fault_id": None,
            "record_type": record_type if record_type in {"maintenance", "defect"} else "maintenance",
            "source": "live",  # _apply_structured_fields below may still override this (see import_historical_defects)
        }
        for f in ENTRY_FIELDS:
            entry[f] = (fields.get(f) or "").strip()
        _apply_structured_fields(entry, fields)
        if not entry["date_occurred"]:
            entry["date_occurred"] = date.today().isoformat()
        data["entries"].append(entry)
        _save(data)
        return True, f"Added entry {entry['ser']}", entry


def import_historical_defects(rows):
    """Bulk-import real past defect records (e.g. from TASL/fleet data
    collected on a ship visit) as a batch, tagged source="historical_import"
    so they stay distinguishable from the technician-entered/AI-drafted
    "live" stream get_defect_history otherwise only ever sees.

    rows: a list of dicts, one per record, with keys loosely matching
    ENTRY_FIELDS/STRUCTURED_TEXT_FIELDS names (case-sensitive; a caller
    reading from a spreadsheet should map its own column headers onto
    these names before calling this). Only "defect" and "date_occurred"
    are required per row; everything else is optional and left blank.

    Loads the logbook once and mints every new ``ser`` from that same
    in-memory copy (via _next_ser), so a large import cannot collide with
    itself; _normalize_data's self-healing recompute of next_ser on the
    next _load() call keeps this safe even if the on-disk value were ever
    stale going in.

    Returns (success, message, {"added": [ser, ...], "skipped": [reason, ...]}).
    Never raises on a malformed row -- it is skipped and reported instead,
    so one bad row in a large sheet doesn't abort the whole import.
    """
    if not isinstance(rows, list):
        return False, "No rows to import", {"added": [], "skipped": []}

    with _LOCK:
        data = _load()
        added = []
        skipped = []
        for index, row in enumerate(rows, start=1):
            if not isinstance(row, dict):
                skipped.append(f"Row {index}: not a valid record")
                continue
            defect = str(row.get("defect") or "").strip()
            if not defect:
                skipped.append(f"Row {index}: missing a defect description")
                continue
            date_occurred = str(row.get("date_occurred") or "").strip()
            if not date_occurred or _parse_date(date_occurred) is None:
                skipped.append(f"Row {index} ({defect}): missing or invalid date_occurred (expected YYYY-MM-DD)")
                continue

            record_type = str(row.get("record_type") or "defect").strip().lower()
            entry = {
                "ser": _next_ser(data), "fault_id": None,
                "record_type": record_type if record_type in {"maintenance", "defect"} else "defect",
            }
            for f in ENTRY_FIELDS:
                entry[f] = str(row.get(f) or "").strip()
            entry["date_occurred"] = date_occurred
            _apply_structured_fields(entry, row)
            # This IS the import path -- always tag it as historical, even if
            # the input sheet happened to carry its own "source" column that
            # _apply_structured_fields just copied in above.
            entry["source"] = "historical_import"
            data["entries"].append(entry)
            added.append(entry["ser"])

        if added:
            _save(data)
        message = f"Imported {len(added)} historical defect record(s)"
        if skipped:
            message += f", skipped {len(skipped)}"
        return True, message, {"added": added, "skipped": skipped}


def update_entry(admin_username, ser, fields):
    """admin_username is already a verified admin identity."""
    with _LOCK:
        data = _load()
        entry = next((e for e in data["entries"] if e["ser"] == ser), None)
        if not entry:
            return False, "Log entry not found"

        for f in ENTRY_FIELDS:
            if f in fields and fields[f] is not None:
                entry[f] = fields[f].strip()
        _apply_structured_fields(entry, fields)
        _save(data)
        return True, f"Updated entry {ser}"


def attach_video(ser, video_url):
    """Attaches a locally-saved video's path/URL to a logbook entry --
    used by the raw-file-upload endpoint, for when Unity has no server
    of its own to host the video and hand us a URL."""
    with _LOCK:
        data = _load()
        entry = next((e for e in data["entries"] if e["ser"] == ser), None)
        if not entry:
            return False, "Log entry not found"

        entry["video"] = (video_url or "").strip()
        _save(data)
        return True, "Video attached"


def acknowledge_resolution(ser, resolved, video_url=None, cause=None, undertaken_by=None,
                            dart_no=None, spares_used=None):
    """Called right after an answer is given, so the user (or Unity on
    their behalf) can mark whether the fault procedure actually fixed
    things. video_url and the human-only fields (cause, undertaken_by,
    dart_no, spares_used) are all optional -- send whichever ones Unity's
    UI actually collects from the technician; anything left out stays
    blank for an admin to fill in later -- open, no admin auth, same
    trust level as /ask."""
    with _LOCK:
        data = _load()
        entry = next((e for e in data["entries"] if e["ser"] == ser), None)
        if not entry:
            return False, "Log entry not found"

        entry["remarks"] = "Resolution reported from assistant. Record actual work, parts used, and verification before closing." if resolved else "Not Resolved"
        if resolved:
            # A chat acknowledgement is not proof that physical work and testing
            # happened, so it must not close the maintenance/defect record.
            entry["work_status"] = "Resolution reported — work details required"
        if video_url:
            entry["video"] = video_url.strip()
        if cause:
            entry["cause"] = cause.strip()
        if undertaken_by:
            entry["undertaken_by"] = undertaken_by.strip()
        if dart_no:
            entry["dart_no"] = dart_no.strip()
        if spares_used:
            entry["spares_used"] = spares_used.strip()
        _save(data)
        return True, "Logbook updated"


def delete_entry(admin_username, ser):
    """admin_username is already a verified admin identity."""
    with _LOCK:
        data = _load()
        entry = next((e for e in data["entries"] if e.get("ser") == ser), None)
        if not entry:
            return False, "Log entry not found"

        data["entries"] = [e for e in data["entries"] if e["ser"] != ser]
        # Maintenance Center keeps the canonical completion history and
        # replays it into Logbook.  Record the deleted bridge identity so that
        # replay is idempotent without undoing an intentional deletion.
        task_key = str(entry.get("maintenance_task_key") or "").strip()
        completed_on = str(entry.get("completed_on") or "").strip()
        if _record_type(entry) == "maintenance" and task_key and _parse_date(completed_on):
            identity = f"{task_key}|{completed_on}"
            deleted = data.setdefault("deleted_maintenance", [])
            if identity not in deleted:
                deleted.append(identity)
                data["deleted_maintenance"] = deleted[-5000:]
        _save(data)
        return True, f"Removed entry {ser}"


def _parse_date(s):
    if not s:
        return None
    try:
        return datetime.strptime(s, "%Y-%m-%d").date()
    except ValueError:
        return None


def _month_bounds(year, month):
    start = date(year, month, 1)
    end = date(year, 12, 31) if month == 12 else date(year, month + 1, 1) - timedelta(days=1)
    return start, end


def get_summary(month=None, year=None, record_type=None):
    """Brought-forward/occurred/rectified/outstanding rollup for one
    calendar month, derived from the full entry list (no separate
    bookkeeping to keep in sync)."""
    today = date.today()
    month = month or today.month
    year = year or today.year
    month_start, month_end = _month_bounds(year, month)

    brought_forward, occurred, rectified, outstanding = [], [], [], []

    for e in list_entries(record_type):
        occ = _parse_date(e["date_occurred"])
        comp = _parse_date(e.get("completed_on"))
        if occ is None:
            continue

        if occ < month_start and (comp is None or comp >= month_start):
            brought_forward.append(e["ser"])
        if month_start <= occ <= month_end:
            occurred.append(e["ser"])
        if comp is not None and month_start <= comp <= month_end:
            rectified.append(e["ser"])
        if occ <= month_end and (comp is None or comp > month_end):
            outstanding.append(e["ser"])

    return {
        "month": month,
        "year": year,
        "brought_forward": {"count": len(brought_forward), "sl_nos": brought_forward},
        "occurred": {"count": len(occurred), "sl_nos": occurred},
        "rectified": {"count": len(rectified), "sl_nos": rectified},
        "outstanding": {"count": len(outstanding), "sl_nos": outstanding},
    }
