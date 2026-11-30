"""Persistent recurring-maintenance reminders.

The username each function takes is already a verified session identity by
the time it gets here -- rag_server.py's get_current_session dependency
checks the bearer token once at the API boundary (see sessions.py), so
these functions no longer re-check a password themselves.
"""

from file_safety import validate_existing
import calendar
import json
import tempfile
import threading
from datetime import date, datetime, timedelta
from storage_resolver import path as storage_path
from pathlib import Path

import subsystem_walkthrough


PROJECT_ROOT = Path(__file__).resolve().parent.parent
SCHEDULE_FILE = storage_path('maintenance')
FREQUENCY_MONTHS = {"monthly": 1, "quarterly": 3, "half_yearly": 6, "annual": 12}
FREQUENCY_DAYS = {"daily": 1, "weekly": 7}
FREQUENCY_LABELS = {
    "daily": "Daily", "weekly": "Weekly", "monthly": "Monthly",
    "quarterly": "Quarterly", "half_yearly": "Half-yearly", "annual": "Annual",
}
_lock = threading.Lock()


def _parse_date(value):
    try:
        return datetime.strptime((value or "").strip(), "%Y-%m-%d").date()
    except (TypeError, ValueError):
        return None


def _task_catalogue():
    tasks = []
    for subsystem in subsystem_walkthrough.list_subsystems():
        code = subsystem["code"]
        detail = subsystem_walkthrough.get_subsystem(code) or {}
        maintenance = detail.get("maintenance_tasks") or {}
        for frequency in FREQUENCY_LABELS:
            for task in maintenance.get(frequency) or []:
                task_id = str(task.get("task_id") or "").strip()
                if not task_id:
                    continue
                tasks.append({
                    "key": f"{code}:{task_id}",
                    "subsystem": code,
                    "subsystem_name": detail.get("full_name", code),
                    "task_id": task_id,
                    "task_name": task.get("task_name", task_id),
                    "description": task.get("description", ""),
                    "frequency": frequency,
                    "frequency_label": FREQUENCY_LABELS[frequency],
                    "duration_minutes": task.get("duration_minutes"),
                    "tools_required": task.get("tools_required") or [],
                })
    return tasks


def _load():
    empty = {"initialized": False, "baseline_date": None, "tasks": {}}
    if not SCHEDULE_FILE.exists():
        return empty
    try:
        with open(SCHEDULE_FILE, "r", encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, json.JSONDecodeError):
        return empty
    if not isinstance(data, dict):
        return empty
    return {
        "initialized": bool(data.get("initialized")),
        "baseline_date": data.get("baseline_date"),
        "initialized_at": data.get("initialized_at"),
        "initialized_by": data.get("initialized_by"),
        "tasks": data.get("tasks") if isinstance(data.get("tasks"), dict) else {},
    }


def _save(data):
    validate_existing(SCHEDULE_FILE, {"tasks": dict})
    SCHEDULE_FILE.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        mode="w", encoding="utf-8", dir=SCHEDULE_FILE.parent,
        prefix="maintenance_schedule_", suffix=".tmp", delete=False,
    ) as temporary:
        json.dump(data, temporary, indent=2, ensure_ascii=False)
        temporary.write("\n")
        temporary_path = Path(temporary.name)
    temporary_path.replace(SCHEDULE_FILE)


def _add_months(day, months):
    month_index = day.month - 1 + months
    year = day.year + month_index // 12
    month = month_index % 12 + 1
    return date(year, month, min(day.day, calendar.monthrange(year, month)[1]))


def _next_due(last_completed, frequency):
    if frequency in FREQUENCY_DAYS:
        return last_completed + timedelta(days=FREQUENCY_DAYS[frequency])
    return _add_months(last_completed, FREQUENCY_MONTHS[frequency])


def initialize(username, baseline_date, task_dates=None):
    """Save the baseline once; later attempts cannot overwrite it."""
    baseline = _parse_date(baseline_date)
    if baseline is None:
        return False, "Enter a valid previous maintenance date"
    if baseline > date.today():
        return False, "Previous maintenance date cannot be in the future"

    with _lock:
        existing = _load()
        if existing["initialized"]:
            return False, "Maintenance schedule has already been initialized"
        supplied_dates = task_dates if isinstance(task_dates, dict) else {}
        task_state = {}
        for task in _task_catalogue():
            completed = _parse_date(supplied_dates.get(task["key"])) or baseline
            if completed > date.today():
                return False, f"Previous date for {task['task_name']} cannot be in the future"
            task_state[task["key"]] = {"last_completed": completed.isoformat()}
        data = {
            "initialized": True,
            "baseline_date": baseline.isoformat(),
            "initialized_at": datetime.now().isoformat(timespec="seconds"),
            "initialized_by": username,
            "tasks": task_state,
        }
        _save(data)
    return True, "Maintenance reminders initialized"


def mark_completed(username, task_key, completed_date=None):
    """Record a completed task and start its next recurring cycle."""
    completed = _parse_date(completed_date) if completed_date else date.today()
    if completed is None:
        return False, "Enter a valid maintenance completion date"
    if completed > date.today():
        return False, "Maintenance completion date cannot be in the future"

    catalogue = {task["key"]: task for task in _task_catalogue()}
    task = catalogue.get((task_key or "").strip())
    if task is None:
        return False, "Maintenance task not found"

    with _lock:
        state = _load()
        if not state["initialized"]:
            return False, "Maintenance schedule has not been initialized"
        previous = _parse_date(
            state["tasks"].get(task["key"], {}).get("last_completed")
            or state["baseline_date"]
        )
        if previous and completed < previous:
            return False, "Completion date cannot be earlier than the last recorded completion"
        if previous and completed == previous:
            # A technician can only complete a scheduled occurrence once. This
            # makes repeated clicks and retries safe without duplicating history.
            return True, f"{task['task_name']} was already marked completed for {completed.isoformat()}"
        task_state = state["tasks"].setdefault(task["key"], {})
        completion_history = task_state.get("completion_history")
        if not isinstance(completion_history, list):
            completion_history = []
        completion_history.append({
            "completed_date": completed.isoformat(),
            "completed_at": datetime.now().isoformat(timespec="seconds"),
            "completed_by": username,
        })
        task_state.update({
            "last_completed": completed.isoformat(),
            "schedule_anchor": completed.isoformat(),
            "last_completed_at": datetime.now().isoformat(timespec="seconds"),
            "last_completed_by": username,
            "completion_history": completion_history[-30:],
        })
        _save(state)
    return True, f"{task['task_name']} marked completed"


def skip_reminders(username, task_keys=None, today=None):
    """Snooze the login reminder without closing the maintenance occurrence."""
    effective_today = today or date.today()
    schedule = get_schedule(today=effective_today)
    if not schedule["initialized"]:
        return False, "Maintenance schedule has not been initialized"
    active_keys = {task["key"] for task in schedule["reminders"]}
    requested = {
        str(item).strip() for item in (task_keys or []) if str(item).strip()
    }
    selected = active_keys & requested if requested else active_keys
    if not selected:
        return False, "No active maintenance reminders were selected"

    snoozed_at = datetime.now().isoformat(timespec="seconds")
    with _lock:
        state = _load()
        for key in selected:
            task_state = state["tasks"].setdefault(key, {})
            task_state["reminder_snoozed_at"] = snoozed_at
            task_state["reminder_snoozed_by"] = username
            task_state["skip_count"] = int(task_state.get("skip_count", 0)) + 1
        _save(state)
    count = len(selected)
    return True, f"{count} maintenance reminder{'s' if count != 1 else ''} snoozed"


def _roll_forward_missed_tasks(state, catalogue, today):
    """Close expired occurrences and migrate the original deferred-reminder format."""
    changed = False
    recorded_at = datetime.now().isoformat(timespec="seconds")
    for task in catalogue:
        saved = state["tasks"].setdefault(task["key"], {})
        last_completed = _parse_date(saved.get("last_completed") or state["baseline_date"])
        anchor = _parse_date(saved.get("schedule_anchor")) or last_completed
        if anchor is None:
            continue

        legacy_skip = bool(saved.get("skipped_at"))
        scheduled_due = _next_due(anchor, task["frequency"])
        is_expired = lambda due: due <= today if legacy_skip else due < today
        if not is_expired(scheduled_due):
            continue

        first_missed = scheduled_due
        missed_through = scheduled_due
        occurrences_missed = 0
        while is_expired(scheduled_due):
            occurrences_missed += 1
            missed_through = scheduled_due
            anchor = scheduled_due
            scheduled_due = _next_due(anchor, task["frequency"])

        history = saved.get("missed_history")
        if not isinstance(history, list):
            history = []
        history.append({
            "scheduled_due": first_missed.isoformat(),
            "missed_through": missed_through.isoformat(),
            "occurrences_missed": occurrences_missed,
            "recorded_at": saved.get("skipped_at") or recorded_at,
            "skipped_by": saved.get("skipped_by") or "SYSTEM",
            "reason": "skipped" if legacy_skip else "missed",
        })
        saved["missed_history"] = history
        saved["schedule_anchor"] = anchor.isoformat()
        saved["missed_count"] = int(saved.get("missed_count", 0)) + occurrences_missed
        saved.pop("skipped_at", None)
        saved.pop("skipped_by", None)
        changed = True
    return changed


def get_schedule(today=None):
    today = today or date.today()
    catalogue = _task_catalogue()
    with _lock:
        state = _load()
        if state["initialized"] and _roll_forward_missed_tasks(state, catalogue, today):
            _save(state)
    if not state["initialized"]:
        return {
            "initialized": False, "baseline_date": None, "tasks": catalogue,
            "reminders": [], "critical_reminders": [],
            "counts": {"overdue": 0, "due_today": 0, "due_soon": 0, "skipped": 0},
        }

    enriched = []
    missed_records = []
    for task in catalogue:
        saved = state["tasks"].get(task["key"], {})
        last_completed = _parse_date(saved.get("last_completed") or state["baseline_date"])
        if last_completed is None:
            continue
        schedule_anchor = _parse_date(saved.get("schedule_anchor")) or last_completed
        next_due = _next_due(schedule_anchor, task["frequency"])
        days_until_due = (next_due - today).days
        status = (
            "overdue" if days_until_due < 0 else
            "due_today" if days_until_due == 0 else
            "due_soon" if days_until_due <= 7 else "upcoming"
        )
        completed_today = last_completed == today
        enriched.append({
            **task, "last_completed": last_completed.isoformat(),
            "next_due": next_due.isoformat(), "days_until_due": days_until_due,
            "status": status,
            "action_state": "completed_today" if completed_today else status,
            "completed_today": completed_today,
            "last_completed_at": saved.get("last_completed_at"),
            "last_completed_by": saved.get("last_completed_by"),
            "completion_history": saved.get("completion_history") if isinstance(saved.get("completion_history"), list) else [],
            "missed_history": saved.get("missed_history") if isinstance(saved.get("missed_history"), list) else [],
            "skipped": False,
            "skipped_at": None,
            "skipped_by": None,
            "skip_count": int(saved.get("skip_count", 0)),
        })

        history = saved.get("missed_history")
        for index, record in enumerate(history if isinstance(history, list) else []):
            scheduled_due = _parse_date(record.get("scheduled_due"))
            reason = "skipped" if record.get("reason") == "skipped" else "missed"
            missed_records.append({
                **task,
                "record_key": f"{task['key']}:{reason}:{index}",
                "next_due": record.get("scheduled_due"),
                "scheduled_due": record.get("scheduled_due"),
                "missed_through": record.get("missed_through") or record.get("scheduled_due"),
                "occurrences_missed": int(record.get("occurrences_missed", 1)),
                "days_until_due": (scheduled_due - today).days if scheduled_due else None,
                "status": reason,
                "skipped": reason == "skipped",
                "missed": True,
                "skipped_at": record.get("recorded_at"),
                "skipped_by": record.get("skipped_by"),
                "completable": False,
            })

    order = {"overdue": 0, "due_today": 1, "due_soon": 2, "upcoming": 3}
    enriched.sort(key=lambda item: (order[item["status"]], item["next_due"], item["subsystem"]))
    reminders = [task for task in enriched if task["status"] != "upcoming"]
    missed_records.sort(key=lambda item: (item.get("scheduled_due") or "", item["subsystem"]), reverse=True)
    critical = missed_records
    return {
        "initialized": True,
        "baseline_date": state["baseline_date"],
        "initialized_by": state.get("initialized_by"),
        "tasks": enriched,
        "reminders": reminders,
        "critical_reminders": critical,
        "counts": {
            name: sum(task["status"] == name for task in enriched)
            for name in ("overdue", "due_today", "due_soon")
        } | {
            "skipped": sum(task["status"] == "skipped" for task in missed_records),
            "missed": sum(task["status"] == "missed" for task in missed_records),
        },
    }
