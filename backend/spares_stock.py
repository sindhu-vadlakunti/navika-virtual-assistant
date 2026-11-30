"""
Spares stock on hand and its movement history (data/spares_stock.json).

The catalogue (spare_parts_catalog.json) says which parts are approved and
how many are required; this file records how many are actually on hand.

Stock changes in two ways:

* Administrators add stock, remove stock or set a counted value
  (adjust(), admin-only at the API boundary).
* The Logbook. A record whose work status is Completed and whose
  "Parts & consumables" lines were Used, Replaced or Installed takes those
  quantities from stock. sync_logbook() compares every record with a
  per-record ledger of what it has already taken, so creating, editing,
  reopening or deleting a record changes stock by exactly the difference,
  and each change leaves a history entry that names the record.

Stock never goes below zero. When a record uses more than is on hand, only
what is on hand is taken, and the movement carries a warning so the count
can be checked; reversing that record later returns exactly what was taken.

Records that existed before stock tracking started are treated as already
accounted for (their usage is recorded in the ledger without changing stock),
because the first stock figures are entered by a count, not derived from
history. Historical imports never affect stock.
"""

import json
import re
import tempfile
import threading
from datetime import datetime
from storage_resolver import path as storage_path
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
STOCK_FILE = storage_path('stock')
MAX_MOVEMENTS = 20000

CONSUMING_ACTIONS = {"used", "replaced", "installed"}
MODES = {"add", "remove", "set"}
REASONS = {
    "add": ["Received from store", "Returned to stock", "Other"],
    "remove": ["Used (not in a Logbook record)", "Damaged or lost", "Issued to another unit", "Other"],
    "set": ["Stock-take count", "Correction", "Other"],
}

_LOCK = threading.Lock()


class StockError(ValueError):
    """A rejected stock change; the message is safe to show to the user."""


def _now():
    return datetime.now().isoformat(timespec="seconds")


def _empty(baseline=None):
    return {"tracking_started": _now(), "stock": {}, "movements": [], "logbook_applied": baseline or {}}


class StockRecoveryRequired(StockError):
    """Existing stock bytes must be preserved until an explicit recovery."""


def _validate_store(data):
    required = {"tracking_started": str, "stock": dict, "movements": list, "logbook_applied": dict}
    if not isinstance(data, dict) or any(key not in data or not isinstance(data[key], kind) for key, kind in required.items()):
        raise StockRecoveryRequired("Stock store requires recovery; existing data was not changed")
    if any(isinstance(v, bool) or not str(v).isdigit() for v in data["stock"].values()):
        raise StockRecoveryRequired("Stock quantities require recovery; existing data was not changed")
    if any(not isinstance(row, dict) for row in data["movements"]) or any(not isinstance(value, dict) for value in data["logbook_applied"].values()):
        raise StockRecoveryRequired("Stock history requires recovery; existing data was not changed")


def _load():
    if not STOCK_FILE.exists():
        return None
    try:
        with open(STOCK_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError) as exc:
        raise StockRecoveryRequired("Stock store requires recovery; existing data was not changed") from exc
    _validate_store(data)
    data["stock"] = {str(k): int(v) for k, v in data["stock"].items()}
    return data


def _save(data):
    if STOCK_FILE.exists():
        _load()  # Validate existing bytes even when called directly after corruption.
    _validate_store(data)
    STOCK_FILE.parent.mkdir(parents=True, exist_ok=True)
    data["movements"] = data["movements"][-MAX_MOVEMENTS:]
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=STOCK_FILE.parent,
                                     prefix="spares_stock_", suffix=".tmp", delete=False) as tmp:
        json.dump(data, tmp, indent=2, ensure_ascii=False)
        tmp.write("\n")
        tmp_path = Path(tmp.name)
    tmp_path.replace(STOCK_FILE)


# ---------------------------------------------------------------- catalogue

def _catalogue(parts):
    """Index catalogue rows by id and by name (for Logbook lines with no id)."""
    by_id = {}
    by_name = {}
    for row in parts:
        part_id = str(row.get("id") or "").strip()
        if not part_id:
            continue
        by_id[part_id.casefold()] = row
        by_name.setdefault(str(row.get("name") or "").strip().casefold(), row)
    return by_id, by_name


def _quantity(raw):
    """Whole units used; a free-text or blank quantity counts as one."""
    match = re.search(r"\d+(\.\d+)?", str(raw or ""))
    if not match:
        return 1
    return max(1, int(round(float(match.group()))))


def _is_completed(entry):
    return str(entry.get("work_status") or "").strip().casefold().startswith("completed")


def desired_usage(entry, by_id, by_name):
    """{part_id: qty} this Logbook record should have taken from stock."""
    if not isinstance(entry, dict) or not _is_completed(entry):
        return {}
    if str(entry.get("source") or "live") == "historical_import":
        return {}
    usage = {}
    for part in entry.get("parts") or []:
        if not isinstance(part, dict):
            continue
        if str(part.get("action") or "Used").strip().casefold() not in CONSUMING_ACTIONS:
            continue
        row = by_id.get(str(part.get("part_id") or "").strip().casefold()) \
            or by_name.get(str(part.get("name") or "").strip().casefold())
        if not row:
            continue
        part_id = str(row["id"])
        usage[part_id] = usage.get(part_id, 0) + _quantity(part.get("quantity"))
    return usage


# ---------------------------------------------------------------- reads

def _ensure(entries, parts):
    """Load the store, creating it on first use with the current Logbook as
    the baseline (already accounted for, no stock change)."""
    data = _load()
    if data is None:
        by_id, by_name = _catalogue(parts)
        baseline = {}
        for entry in entries or []:
            usage = desired_usage(entry, by_id, by_name)
            if usage:
                baseline[str(entry.get("ser"))] = {pid: {"requested": q, "taken": 0, "baseline": True} for pid, q in usage.items()}
        data = _empty(baseline)
        _save(data)
    return data


def snapshot(parts, entries, movement_limit=50):
    """Stock for every catalogue part, the last change per part and the most
    recent movements (newest first)."""
    with _LOCK:
        data = _ensure(entries, parts)
        last_change = {}
        for movement in data["movements"]:
            last_change[movement.get("part_id")] = movement.get("at")
        stock = {str(row["id"]): data["stock"].get(str(row["id"]), 0) for row in parts if row.get("id")}
        return {
            "tracking_started": data["tracking_started"],
            "stock": stock,
            "last_change": last_change,
            "movements": list(reversed(data["movements"][-movement_limit:])) if movement_limit else [],
            "has_movements": bool(data["movements"]),
        }


def history(part_id, limit=100):
    with _LOCK:
        data = _load() or _empty()
        rows = [m for m in data["movements"] if m.get("part_id") == str(part_id)]
        return list(reversed(rows[-limit:]))


# ---------------------------------------------------------------- changes

def _record(data, part, delta, kind, reason, by, note="", ser=None, warning=""):
    part_id = str(part["id"])
    after = data["stock"].get(part_id, 0)
    movement = {
        "id": f"m{len(data['movements']) + 1}-{datetime.now().strftime('%Y%m%d%H%M%S%f')}",
        "at": _now(),
        "part_id": part_id,
        "part_name": str(part.get("name") or ""),
        "delta": delta,
        "type": kind,
        "reason": reason,
        "note": note,
        "logbook_ser": ser,
        "by": by or "",
        "stock_after": after,
    }
    if warning:
        movement["warning"] = warning
    data["movements"].append(movement)
    return movement


def adjust(part, mode, quantity, reason, note, by, entries=None, parts=None):
    """Administrator stock change. Raises StockError on an invalid request."""
    if mode not in MODES:
        raise StockError("Choose Add stock, Remove stock or Set count.")
    try:
        quantity = int(quantity)
    except (TypeError, ValueError):
        raise StockError("Enter a whole number.")
    reason = str(reason or "").strip()[:80]
    note = str(note or "").strip()[:300]
    if not reason:
        raise StockError("Choose a reason.")
    with _LOCK:
        data = _ensure(entries, parts or [part])
        part_id = str(part["id"])
        current = data["stock"].get(part_id, 0)
        if mode == "add":
            if quantity < 1:
                raise StockError("Enter a quantity of at least 1.")
            new = current + quantity
        elif mode == "remove":
            if quantity < 1:
                raise StockError("Enter a quantity of at least 1.")
            if quantity > current:
                raise StockError(f"You cannot remove more than the stock on hand ({current}).")
            new = current - quantity
        else:
            if quantity < 0:
                raise StockError("The count cannot be below zero.")
            if quantity == current:
                raise StockError("The count is already the same.")
            new = quantity
        data["stock"][part_id] = new
        movement = _record(data, part, new - current, mode, reason, by, note=note)
        _save(data)
        return new, movement


def sync_logbook(entries, parts, by=""):
    """Bring stock in line with the Logbook. Returns warnings (strings) for
    any change that could not be taken in full."""
    by_id, by_name = _catalogue(parts)
    rows = {str(row["id"]): row for row in parts if row.get("id")}
    warnings = []
    with _LOCK:
        data = _ensure(entries, parts)
        applied = data["logbook_applied"]
        current = {str(entry.get("ser")): entry for entry in entries or [] if isinstance(entry, dict)}
        changed = False
        for ser in sorted(set(current) | set(applied), key=lambda s: int(s) if s.isdigit() else 0):
            entry = current.get(ser)
            want = desired_usage(entry, by_id, by_name) if entry else {}
            have = applied.get(ser) or {}
            if entry is None:
                why = f"Logbook record #{ser} deleted"
            elif not _is_completed(entry):
                why = f"Logbook record #{ser} reopened"
            else:
                why = f"Logbook record #{ser} edited"
            who = by or (entry or {}).get("undertaken_by") or "Logbook"
            ledger = {}
            for part_id in set(want) | set(have):
                row = rows.get(part_id)
                old = have.get(part_id) or {"requested": 0, "taken": 0}
                requested = want.get(part_id, 0)
                if old.get("baseline"):
                    # Counted before tracking started: it took nothing from the
                    # tracked stock, so only a later change to it counts.
                    if requested == old.get("requested"):
                        ledger[part_id] = old
                        continue
                    old = {"requested": old.get("requested", 0), "taken": 0}
                if row is None:
                    continue
                taken = int(old.get("taken") or 0)
                stock_now = data["stock"].get(part_id, 0)
                if requested > old.get("requested", 0):
                    need = requested - old.get("requested", 0)
                    take = min(need, stock_now)
                    warning = ""
                    if take < need:
                        warning = (f"Logbook record #{ser} records {need} × {row.get('name')} used, "
                                   f"but only {stock_now} {'was' if stock_now == 1 else 'were'} in stock. Check the count.")
                        warnings.append(warning)
                    data["stock"][part_id] = stock_now - take
                    if take or warning:
                        _record(data, row, -take, "logbook", f"Used in Logbook #{ser}", who, ser=ser, warning=warning)
                    taken += take
                elif requested < old.get("requested", 0):
                    keep = min(taken, requested)
                    give = taken - keep
                    if give:
                        data["stock"][part_id] = stock_now + give
                        _record(data, row, give, "logbook", why, who, ser=ser)
                    taken = keep
                if requested:
                    ledger[part_id] = {"requested": requested, "taken": taken}
            if ledger != have:
                changed = True
                if ledger:
                    applied[ser] = ledger
                else:
                    applied.pop(ser, None)
        if changed:
            _save(data)
    return warnings
