"""
Spare-parts catalog lookup: scans a fault's procedure text for any part
name from spare_parts_catalog.json, so the logbook's Spares Used column
can be pre-filled with whatever the procedure actually calls for. This
narrows, but doesn't replace, the human step of confirming which spares
were physically used -- it can only suggest parts the procedure text
mentions by name, not ones a technician swapped for an undocumented reason.
"""

import json
import re
from storage_resolver import path as storage_path
from pathlib import Path

CATALOG_FILE = storage_path('spare_catalog')
SPARE_IMAGES_DIR = storage_path('spare_images')
_IMAGE_SUFFIXES = (".png", ".jpg", ".jpeg", ".webp")


def company_catalog():
    """The Company catalogue (baseline/approved revision) as stored."""
    with open(CATALOG_FILE, "r", encoding="utf-8-sig") as f:
        data = json.load(f)
    if not isinstance(data, dict):
        raise ValueError("spare_parts_catalog.json must contain a JSON object")
    return data


def _load_catalog():
    """Effective catalogue: Company catalogue plus this ship's overrides."""
    import ship_overrides
    return ship_overrides.effective("spares", None, company_catalog())


def _part_image_url(part_id, image_dir=None):
    """Return an approved local part photograph, if one has been supplied.

    Photos are optional. Technicians may add ``<PART-ID>.png`` (or JPG/WebP)
    to web/assets/spare-parts without changing the catalogue source data.
    """
    safe_id = re.sub(r"[^A-Za-z0-9_-]", "", str(part_id or ""))
    if not safe_id:
        return ""
    for suffix in _IMAGE_SUFFIXES:
        if ((image_dir if image_dir is not None else Path(SPARE_IMAGES_DIR)) / f"{safe_id}{suffix}").is_file():
            return f"/static/assets/spare-parts/{safe_id}{suffix}"
    return ""


def _load_parts():
    names = []
    seen = set()
    for row in list_spares():
        if row["location"] not in ("Critical onboard", "Base / depot"):
            continue
        name = row["name"]
        key = name.casefold()
        if key not in seen:
            seen.add(key)
            names.append(name)
    return names


def list_spares():
    """Flatten every catalogue section into rows understood by /reference/spares."""
    data = _load_catalog()
    rows = []
    # Bind once per listing, not once per part and candidate extension.
    image_dir = Path(SPARE_IMAGES_DIR)

    def add(item, *, name_keys, id_keys=(), location, category,
            subsystem_key="", qty_key="", default_qty="Not recorded",
            criticality_key="", detail_fields=()):
        if not isinstance(item, dict):
            return
        name = next((item.get(key) for key in name_keys if item.get(key)), "")
        if not name:
            return
        item_id = next((item.get(key) for key in id_keys if item.get(key)), "")
        quantity = item.get(qty_key, default_qty) if qty_key else default_qty
        if quantity is None or quantity == "":
            quantity = default_qty
        row = {
            "id": str(item_id),
            "name": str(name),
            "subsystem": str(item.get(subsystem_key) or category) if subsystem_key else category,
            "criticality": str(item.get(criticality_key) or "STANDARD").upper() if criticality_key else "STANDARD",
            "quantity": quantity,
            "location": location,
            "category": category,
        }
        details = {
            label: item[field]
            for field, label in detail_fields
            if item.get(field) not in (None, "")
        }
        if details:
            row["details"] = details
        image_url = _part_image_url(row["id"], image_dir)
        if image_url:
            row["image_url"] = image_url
        if item.get("_provenance"):
            row["provenance"] = item["_provenance"]
        rows.append(row)

    onboard = data.get("critical_onboard_spares", {})
    for item in onboard.get("spares", []):
        add(item, name_keys=("item",), id_keys=("id",), location="Critical onboard",
            category="Critical onboard spares", subsystem_key="subsystem",
            qty_key="qty", default_qty=onboard.get("quantity_per_system", 1),
            criticality_key="criticality")

    for key, group in data.get("base_and_depot_spares", {}).get("categories", {}).items():
        category = " ".join(str(key).replace("_", " ").split()).title()
        for item in group.get("items", []):
            add(item, name_keys=("description", "item"),
                id_keys=("item_id", "id"), location="Base / depot",
                category=category, subsystem_key="subsystem", qty_key="qty",
                criticality_key="criticality")

    for item in data.get("special_maintenance_tools", {}).get("tools", []):
        add(item, name_keys=("tool_name",), id_keys=("id",),
            location="Special maintenance tools", category="Special Maintenance Tools",
            qty_key="qty",
            detail_fields=(("usage", "Usage"), ("safety_note", "Safety note"),
                           ("grease_type", "Grease type"), ("includes", "Includes")))

    for item in data.get("maintenance_installation_and_workshop_tools", {}).get("tools", []):
        add(item, name_keys=("tool_name",), id_keys=("id",), location="Workshop tools",
            category="Maintenance / Installation Tools",
            qty_key="qty",
            detail_fields=(("spec_reference", "Specification reference"), ("usage", "Usage")))

    for item in data.get("repair_facility_stes_and_ate", {}).get("test_equipment", []):
        add(item, name_keys=("equipment_name",), id_keys=("id",),
            location="STE / ATE equipment", category="Repair Facility Test Equipment",
            qty_key="qty",
            detail_fields=(("spec_reference", "Specification reference"), ("function", "Function")))

    for item in data.get("consumables_and_safety_gear", {}).get("items", []):
        add(item, name_keys=("item_name",), id_keys=("id",),
            location="Consumables & safety",
            category=str(item.get("category") or "Consumables & Safety"),
            qty_key="qty",
            detail_fields=(("purpose", "Purpose"),))

    return sorted(rows, key=lambda row: (
        row["location"] != "Critical onboard",
        row["location"].casefold(),
        row["name"].casefold(),
        row["id"].casefold(),
    ))


_PART_NAMES = _load_parts()


def reload():
    """Reload catalogue names after an admin updates the source JSON."""
    global _PART_NAMES
    _PART_NAMES = _load_parts()


def find_matching_parts(text):
    """Returns catalog part names that appear (case-insensitively) in
    text, longest first so a specific part name isn't overshadowed by a
    shorter one that happens to be a substring of it."""
    if not text:
        return []
    normalized = re.sub(r"\s+", " ", text).casefold()
    matches = [name for name in _PART_NAMES if name.casefold() in normalized]
    matches.sort(key=len, reverse=True)
    return matches


def find_matching_part_records(text):
    """Return traceable catalogue recommendations mentioned by a procedure.

    These are recommendations from NAVIKA's source procedure, not evidence
    that a technician actually consumed or replaced the item.
    """
    if not text:
        return []
    normalized = re.sub(r"\s+", " ", text).casefold()
    matches = [
        {
            "part_id": row["id"],
            "name": row["name"],
            "recommended_qty": str(row.get("quantity") or ""),
            "source": row.get("location") or "",
            "criticality": row.get("criticality") or "",
        }
        for row in list_spares()
        if row.get("name") and row["name"].casefold() in normalized
        and row["location"] in ("Critical onboard", "Base / depot")
    ]
    matches.sort(key=lambda item: len(item["name"]), reverse=True)
    return matches


def _part_key(part_id, name):
    """Rolls up by part_id when one is recorded, falling back to name --
    logbook rows are technician-typed and don't always carry a part_id."""
    part_id = str(part_id or "").strip()
    name = str(name or "").strip()
    return (part_id.lower() if part_id else "", name.lower())


def _quantity_to_number(raw):
    """Best-effort numeric parse of a free-text quantity field (e.g. "2",
    "2 units"); falls back to counting the line as one use when it isn't a
    clean number, since a used part is still a used part either way."""
    match = re.search(r"\d+(\.\d+)?", str(raw or ""))
    if not match:
        return 1
    value = float(match.group())
    return int(value) if value.is_integer() else value


def get_consumption_analytics(list_entries_fn):
    """Roll up spares usage across every logbook entry (defect and
    maintenance rows both -- ``parts``/``recommended_parts`` can appear on
    either) into a by-part and by-subsystem view.

    list_entries_fn is injected (normally logbook.list_entries) rather than
    imported directly, since logbook.py has no reason to import this module
    back and importing it here would risk a circular import if that ever
    changes.

    "subsystem" here is a proxy: logbook entries have no dedicated
    subsystem field, so this groups by asset_id/asset_name, the closest
    thing recorded on a row.
    """
    by_part = {}
    by_subsystem = {}

    def _subsystem_of(entry):
        return str(entry.get("asset_id") or entry.get("asset_name") or "Unclassified").strip() or "Unclassified"

    for entry in list_entries_fn(None):
        ser = str(entry.get("ser") or "")
        subsystem = _subsystem_of(entry)
        subsystem_bucket = by_subsystem.setdefault(subsystem, {
            "subsystem": subsystem, "total_parts_used": 0, "part_counts": {}, "defect_sers": set(),
        })

        used_parts = entry.get("parts") if isinstance(entry.get("parts"), list) else []
        for part in used_parts:
            if not isinstance(part, dict):
                continue
            key = _part_key(part.get("part_id"), part.get("name"))
            if key == ("", ""):
                continue
            bucket = by_part.setdefault(key, {
                "part_id": part.get("part_id") or "", "name": part.get("name") or part.get("part_id") or "",
                "times_used": 0, "total_quantity": 0, "times_recommended": 0,
                "subsystems": set(), "defect_sers": set(),
            })
            bucket["times_used"] += 1
            bucket["total_quantity"] += _quantity_to_number(part.get("quantity"))
            bucket["subsystems"].add(subsystem)
            if ser:
                bucket["defect_sers"].add(ser)
                subsystem_bucket["defect_sers"].add(ser)
            subsystem_bucket["total_parts_used"] += 1
            subsystem_bucket["part_counts"][key] = subsystem_bucket["part_counts"].get(key, 0) + 1

        recommended_parts = entry.get("recommended_parts") if isinstance(entry.get("recommended_parts"), list) else []
        for part in recommended_parts:
            if not isinstance(part, dict):
                continue
            key = _part_key(part.get("part_id"), part.get("name"))
            if key == ("", ""):
                continue
            bucket = by_part.setdefault(key, {
                "part_id": part.get("part_id") or "", "name": part.get("name") or part.get("part_id") or "",
                "times_used": 0, "total_quantity": 0, "times_recommended": 0,
                "subsystems": set(), "defect_sers": set(),
            })
            bucket["times_recommended"] += 1

    by_part_rows = []
    for bucket in by_part.values():
        by_part_rows.append({
            "part_id": bucket["part_id"],
            "name": bucket["name"],
            "times_used": bucket["times_used"],
            "total_quantity": bucket["total_quantity"],
            "times_recommended": bucket["times_recommended"],
            "subsystems": sorted(bucket["subsystems"]),
            "defect_sers": sorted(bucket["defect_sers"], key=lambda s: int(s) if s.isdigit() else 0),
        })
    by_part_rows.sort(key=lambda row: (-row["times_used"], -row["times_recommended"], row["name"].lower()))

    part_names = {key: bucket["name"] for key, bucket in by_part.items()}
    by_subsystem_rows = []
    for bucket in by_subsystem.values():
        top_parts = sorted(bucket["part_counts"].items(), key=lambda item: -item[1])[:5]
        by_subsystem_rows.append({
            "subsystem": bucket["subsystem"],
            "total_parts_used": bucket["total_parts_used"],
            "defect_count": len(bucket["defect_sers"]),
            "top_parts": [{"name": part_names.get(key, key[1] or key[0]), "times_used": count} for key, count in top_parts],
        })
    by_subsystem_rows.sort(key=lambda row: -row["total_parts_used"])

    return {"success": True, "by_part": by_part_rows, "by_subsystem": by_subsystem_rows}
