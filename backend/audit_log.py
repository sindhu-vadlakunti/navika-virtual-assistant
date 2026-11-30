"""Lightweight append-only trail of superadmin actions.

Purely a debugging/visibility aid for the developer -- not an access-control
feature, so there's no locking beyond a single append (each line is written
in one write() call, effectively atomic at this traffic volume) and no
attempt to be tamper-proof.
"""

import json
import logging
import threading
from datetime import datetime, timezone
from storage_resolver import path as storage_path
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
LOG_FILE = storage_path('audit')

_lock = threading.Lock()


def _redact(value):
    if isinstance(value, dict):
        return {key: ("[redacted]" if any(term in key.lower() for term in
                ("password", "token", "secret", "authorization", "cookie")) else _redact(item))
                for key, item in value.items()}
    if isinstance(value, list):
        return [_redact(item) for item in value]
    return value


def append(actor, action, target=None, details=None):
    entry = {
        "ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "actor": actor,
        "action": action,
        "target": target,
        "details": _redact(details or {}),
    }
    try:
        import storage_resolver as storage
        current = storage.state()
        target = storage.maintenance_audit() if isinstance(LOG_FILE, storage.ScopedPath) and current['mode'] == 'legacy' and current['installation_id'] else LOG_FILE
        target.parent.mkdir(parents=True, exist_ok=True)
        with _lock:
            with open(target, "a", encoding="utf-8") as f:
                f.write(json.dumps(entry, ensure_ascii=False) + "\n")
        return True
    except (OSError, ValueError):
        # The domain operation may already have committed. Do not falsely
        # report failure and encourage duplicate uploads/stock adjustments.
        logging.getLogger(__name__).error("Audit persistence unavailable; action=%s", action)
        return False


def read(limit=200):
    """Most recent entries first."""
    import storage_resolver as storage
    files = [LOG_FILE]
    if isinstance(LOG_FILE, storage.ScopedPath) and storage.state()['installation_id']:
        files.append(storage.maintenance_audit())
    with _lock:
        lines = []
        for file in files:
            if file.exists():
                with open(file, 'r', encoding='utf-8') as f:
                    lines.extend(f.readlines())
    entries = []
    for line in lines:
        line = line.strip()
        if not line:
            continue
        try:
            entries.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    entries.reverse()
    return sorted(entries, key=lambda entry: entry.get('ts', ''), reverse=True)[:limit]
