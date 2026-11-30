"""Superadmin read/write store for the four reference-content documents:
safety precautions, tools reference, system specifications, and the spare
parts catalog.

Each is addressed by a fixed, named key (see CONTENT_PATHS) -- this is
deliberately NOT a general file browser: only these four specific,
already-approved documents are reachable, nothing else under data/.

Safety/tools/specs are already read fresh on every request by
reference_gallery.py's _load_json, so a write here is visible immediately.
The spare parts catalog is cached at import in spare_parts.py -- write()
calls spare_parts.reload() so an edit doesn't need a restart either.
"""

import json
import os
import shutil
import tempfile
import uuid
import threading
from datetime import datetime, timezone
from storage_resolver import path as storage_path
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATASET_DIR = storage_path('dataset')
BACKUP_DIR = storage_path('reference_backups')

CONTENT_PATHS = {
    "safety": DATASET_DIR / "safety_precautions.json",
    "tools": DATASET_DIR / "tools_reference.json",
    "specs": DATASET_DIR / "system_specifications.json",
    "spares": storage_path('spare_catalog'),
}

_lock = threading.Lock()


def keys():
    return sorted(CONTENT_PATHS)


def read(key):
    path = CONTENT_PATHS.get(key)
    if path is None:
        raise ValueError(f"Unknown reference content key: {key}")
    if not path.exists():
        return None
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def write(key, data):
    """Atomic write (temp file + os.replace) plus a timestamped backup of
    the previous version. Reloads spare_parts.py's cache when key=="spares"
    so the edit is live immediately, matching the other three keys (which
    are already read fresh on every request)."""
    path = CONTENT_PATHS.get(key)
    if path is None:
        raise ValueError(f"Unknown reference content key: {key}")

    with _lock:
        _write_unlocked(key, data, path)

    if key == "spares":
        import spare_parts
        spare_parts.reload()


def _write_unlocked(key, data, path):
    if path.exists():
        BACKUP_DIR.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S-%f") + "-" + uuid.uuid4().hex
        shutil.copy2(path, BACKUP_DIR / f"{path.name}.{stamp}.bak")

    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_path = tempfile.mkstemp(dir=str(path.parent), prefix=f".{key}_", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
        os.replace(tmp_path, path)
    except Exception:
        try:
            os.remove(tmp_path)
        except OSError:
            pass
        raise


def update_spare_quantity(part_id, location, quantity):
    """Company-level edit of one catalogue item's required quantity, without
    replacing other content. The Spares page editor does not use this: ship
    quantities are ship overrides (ship_overrides.set_spare_quantity)."""
    collections = {
        "Critical onboard": ("critical_onboard_spares", "spares"),
        "Base / depot": ("base_and_depot_spares", "categories"),
        "Special maintenance tools": ("special_maintenance_tools", "tools"),
        "Workshop tools": ("maintenance_installation_and_workshop_tools", "tools"),
        "STE / ATE equipment": ("repair_facility_stes_and_ate", "test_equipment"),
        "Consumables & safety": ("consumables_and_safety_gear", "items"),
    }
    if location not in collections:
        raise ValueError("Unknown spare catalogue section")

    path = CONTENT_PATHS["spares"]
    with _lock:
        with open(path, "r", encoding="utf-8-sig") as f:
            data = json.load(f)

        first, second = collections[location]
        section = data.get(first, {})
        if location == "Base / depot":
            items = [
                item
                for category in section.get(second, {}).values()
                for item in category.get("items", [])
            ]
        else:
            items = section.get(second, [])

        matches = [
            item for item in items
            if str(item.get("id") or item.get("item_id") or "") == str(part_id)
        ]
        if len(matches) != 1:
            raise ValueError("Spare part not found in the selected catalogue section")

        matches[0]["qty"] = quantity
        _write_unlocked("spares", data, path)

    import spare_parts
    spare_parts.reload()
    return quantity


# ---- Maintenance task catalogue -------------------------------------
# Each subsystem's maintenance_tasks live inside its own data.json (they
# aren't a standalone file), so these two functions edit just that one
# field in place rather than exposing the whole per-subsystem record.

def _subsystem_data_path(code):
    import subsystem_walkthrough
    code = str(code or "").strip().upper()
    if code not in subsystem_walkthrough.SUBSYSTEM_CODES:
        raise ValueError(f"Unknown subsystem code: {code}")
    return DATASET_DIR / code / "data.json"


def read_subsystem_maintenance(code):
    path = _subsystem_data_path(code)
    if not path.exists():
        return {}
    with open(path, "r", encoding="utf-8-sig") as f:
        record = json.load(f)
    return record.get("maintenance_tasks") or {}


def write_subsystem_maintenance(code, maintenance_tasks):
    path = _subsystem_data_path(code)
    with _lock:
        with open(path, "r", encoding="utf-8-sig") as f:
            record = json.load(f)
        record["maintenance_tasks"] = maintenance_tasks

        BACKUP_DIR.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S-%f") + "-" + uuid.uuid4().hex
        shutil.copy2(path, BACKUP_DIR / f"{path.parent.name}_data.json.{stamp}.bak")

        fd, tmp_path = tempfile.mkstemp(dir=str(path.parent), prefix=".data_", suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(record, f, indent=2, ensure_ascii=False)
            os.replace(tmp_path, path)
        except Exception:
            try:
                os.remove(tmp_path)
            except OSError:
                pass
            raise

    import subsystem_walkthrough
    subsystem_walkthrough._records.cache_clear()
