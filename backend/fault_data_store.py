"""Superadmin CRUD store for data/fault_data.json.

Separate from settings_store.py -- fault records are structured entries
with their own shape (fault_id, fault_name, subsystem, trigger_keywords,
fixed_answer EN/HI, ...), not simple key/value settings.

fault_router.py (plus 7 other independent readers across this codebase --
language_detect.py, query_correction.py, stt_module.py, tts_module.py,
visual_guide_service.py, rewrite_fixed_fault_wording.py, warm_tts_cache.py)
each load this file with their own json.load rather than reading it fresh
per call, so every write here is atomic (temp file + os.replace) and backed
up (a timestamped copy of the previous version is kept before overwriting).
This module owns the only *write* path; the 8 existing readers are
untouched. See fault_router.FaultRouter.reload() for how the in-process
router picks up a change immediately after a write here.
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
FAULT_DATA_FILE = storage_path('faults')
BACKUP_DIR = storage_path('reference_backups')

_lock = threading.RLock()


def _load_locked():
    """Caller must already hold _lock."""
    with open(FAULT_DATA_FILE, "r", encoding="utf-8-sig") as f:
        return json.load(f)


def load():
    """Every fault record, in file order."""
    with _lock:
        return _load_locked()


def get(fault_id):
    for fault in load():
        if fault.get("fault_id") == fault_id:
            return fault
    return None


def _backup_locked():
    """Caller must already hold _lock. No-op if there's nothing to back up
    yet (e.g. a from-scratch file)."""
    if not FAULT_DATA_FILE.exists():
        return
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S-%f") + "-" + uuid.uuid4().hex
    shutil.copy2(FAULT_DATA_FILE, BACKUP_DIR / f"fault_data.json.{stamp}.bak")


def _save_locked(records):
    """Caller must already hold _lock. Atomic write (temp file +
    os.replace), preceded by a timestamped backup of the file being
    replaced -- a bad edit is always recoverable from data/.backups/."""
    _backup_locked()
    fd, tmp_path = tempfile.mkstemp(
        dir=str(FAULT_DATA_FILE.parent), prefix=".fault_data_", suffix=".tmp"
    )
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(records, f, indent=2, ensure_ascii=False)
        os.replace(tmp_path, FAULT_DATA_FILE)
    except Exception:
        try:
            os.remove(tmp_path)
        except OSError:
            pass
        raise


def save(records):
    with _lock:
        _save_locked(records)


def upsert(record):
    """Inserts a new fault (appended) or replaces an existing one with the
    same fault_id, in place. Returns the full saved record list."""
    fault_id = str(record.get("fault_id") or "").strip()
    if not fault_id:
        raise ValueError("fault_id is required")
    record = dict(record, fault_id=fault_id)

    with _lock:
        records = _load_locked()
        replaced = False
        updated = []
        for existing in records:
            if existing.get("fault_id") == fault_id:
                updated.append(record)
                replaced = True
            else:
                updated.append(existing)
        if not replaced:
            updated.append(record)
        _save_locked(updated)
    return updated


def delete(fault_id):
    """Returns True if a matching fault was found and removed, False if
    fault_id didn't exist (nothing written in that case)."""
    with _lock:
        records = _load_locked()
        remaining = [r for r in records if r.get("fault_id") != fault_id]
        if len(remaining) == len(records):
            return False
        _save_locked(remaining)
    return True
