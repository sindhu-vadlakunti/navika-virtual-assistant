"""Direct, configured-name subsystem lookups for the Oculus client."""

from __future__ import annotations

import json
import re
from copy import deepcopy
from storage_resolver import path as storage_path
from pathlib import Path

import subsystem_walkthrough


PROJECT_ROOT = Path(__file__).resolve().parent.parent
REGISTRY_FILE = storage_path('subsystem_names')
REGISTRY_SCHEMA_VERSION = 1


class RegistryConfigurationError(ValueError):
    """The manually maintained Oculus-name registry is not safe to use."""


_UNIT_SUFFIXES = {
    "mm": "mm", "kg": "kg", "minutes": "minutes", "minute": "minute",
    "vdc": "VDC", "vac": "VAC", "hz": "Hz", "kva": "kVA",
    "kw": "kW", "rpm": "RPM", "mbar": "mbar", "ah": "Ah",
}


def _normalized_name(value):
    return " ".join(str(value or "").strip().casefold().split())


def _display_label(value):
    text = re.sub(r"[_-]+", " ", str(value or "")).strip()
    acronyms = {"ip", "rf", "iff", "slb"}
    return " ".join(
        word.upper() if word.lower() in acronyms else word.capitalize()
        for word in text.split()
    )


def _label_and_unit(key):
    key_text = str(key or "")
    lowered = key_text.lower()
    for suffix, unit in _UNIT_SUFFIXES.items():
        token = "_" + suffix
        if lowered.endswith(token):
            return _display_label(key_text[:-len(token)]), unit
    return _display_label(key_text), None


def _string_value(value):
    if isinstance(value, bool):
        return "true" if value else "false"
    return "" if value is None else str(value)


def _flatten_values(value, path=()):
    """Flatten arbitrary specification JSON into Unity-friendly rows."""
    if isinstance(value, dict):
        rows = []
        for key, child in value.items():
            rows.extend(_flatten_values(child, path + (key,)))
        return rows
    if isinstance(value, list):
        rows = []
        for index, child in enumerate(value, start=1):
            rows.extend(_flatten_values(child, path + (f"item_{index}",)))
        return rows

    leaf = path[-1] if path else "value"
    leaf_label, unit = _label_and_unit(leaf)
    parents = [_display_label(item) for item in path[:-1]]
    label = " / ".join(parents + [leaf_label]) if parents else leaf_label
    row = {"label": label, "value": _string_value(value)}
    if unit:
        row["unit"] = unit
    return [row]


def display_specifications(specifications):
    """Convert canonical specification dictionaries to the supplied array shape."""
    if not isinstance(specifications, dict):
        return []
    sections = []
    for name, value in specifications.items():
        section_name, section_unit = _label_and_unit(name)
        if isinstance(value, (dict, list)):
            values = _flatten_values(value)
        else:
            row = {"label": section_name, "value": _string_value(value)}
            if section_unit:
                row["unit"] = section_unit
            values = [row]
        sections.append({"name": section_name, "values": values})
    return sections


def load_registry(path=None):
    """Read and fully validate the editable registry on every call."""
    registry_path = Path(path) if path is not None else REGISTRY_FILE
    try:
        payload = json.loads(registry_path.read_text(encoding="utf-8-sig"))
    except (OSError, json.JSONDecodeError) as exc:
        raise RegistryConfigurationError(f"Could not read registry: {exc}") from exc

    if not isinstance(payload, dict) or payload.get("schema_version") != REGISTRY_SCHEMA_VERSION:
        raise RegistryConfigurationError(
            f"Registry schema_version must be {REGISTRY_SCHEMA_VERSION}"
        )
    entries = payload.get("subsystems")
    if not isinstance(entries, list):
        raise RegistryConfigurationError("Registry subsystems must be a list")

    valid_codes = set(subsystem_walkthrough.SUBSYSTEM_CODES)
    seen_names = set()
    seen_codes = set()
    validated = []
    for index, entry in enumerate(entries):
        if not isinstance(entry, dict):
            raise RegistryConfigurationError(f"Registry entry {index} must be an object")
        request_name = str(entry.get("request_name") or "").strip()
        code = str(entry.get("code") or "").strip().upper()
        enabled = entry.get("enabled", True)
        if not request_name:
            raise RegistryConfigurationError(f"Registry entry {index} has no request_name")
        if code not in valid_codes:
            raise RegistryConfigurationError(
                f"Registry entry {request_name!r} has unknown code {code!r}"
            )
        if not isinstance(enabled, bool):
            raise RegistryConfigurationError(
                f"Registry entry {request_name!r} enabled must be true or false"
            )
        normalized = _normalized_name(request_name)
        if normalized in seen_names:
            raise RegistryConfigurationError(f"Duplicate request_name: {request_name}")
        if code in seen_codes:
            raise RegistryConfigurationError(f"Duplicate subsystem code: {code}")
        seen_names.add(normalized)
        seen_codes.add(code)
        validated.append({
            "request_name": request_name, "code": code, "enabled": enabled,
        })
    return {"schema_version": REGISTRY_SCHEMA_VERSION, "subsystems": validated}


def list_enabled_names(path=None):
    return [
        {"name": entry["request_name"], "code": entry["code"]}
        for entry in load_registry(path)["subsystems"] if entry["enabled"]
    ]


def resolve_name(subsystem_name, path=None):
    normalized = _normalized_name(subsystem_name)
    if not normalized:
        return None
    for entry in load_registry(path)["subsystems"]:
        if entry["enabled"] and _normalized_name(entry["request_name"]) == normalized:
            return deepcopy(entry)
    return None


def build_subsystem_detail(code):
    record = subsystem_walkthrough.get_subsystem(code)
    if record is None:
        return None
    raw_specifications = deepcopy(record.get("specifications") or {})
    return {
        "id": code,
        "name": record.get("full_name") or code,
        "description": record.get("description") or "",
        "specifications": display_specifications(raw_specifications),
        "rawSpecifications": raw_specifications,
        "maintenanceSchedule": deepcopy(record.get("maintenance_tasks") or {}),
        "faults": deepcopy(record.get("faults") or []),
        "startupProcedure": deepcopy(record.get("startup_procedure") or {}),
        "testProcedures": deepcopy(record.get("test_procedures") or []),
        "images": deepcopy(record.get("images") or []),
    }


def lookup_subsystem(subsystem_name, path=None):
    entry = resolve_name(subsystem_name, path)
    if entry is None:
        return None
    detail = build_subsystem_detail(entry["code"])
    if detail is None:
        raise RegistryConfigurationError(
            f"Configured subsystem data is missing for {entry['code']}"
        )
    return {
        "requested_name": entry["request_name"],
        "subsystem_code": entry["code"],
        "data": detail,
    }
