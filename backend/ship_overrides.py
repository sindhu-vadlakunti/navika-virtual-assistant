"""Ship additions/overrides layered over Company reference content.

    effective = Company baseline/approved revision + ship overrides

Company files are only ever read here. Every ship change is stored in the
ship-owned 'overrides' storage scope (one JSON file per category), so
backup, migration, reset quarantine and rollback carry it with the rest of
the ship and a new deployment starts from Company content only.

Each baseline item has a stable identity inside its collection (its own id
field, or a normalized name for collections without one). An entry is one of:

    edit  -- changed fields for a baseline item (baseline itself untouched)
    hide  -- the baseline item is not shown on this ship
    add   -- a ship-only item, with a generated SHIP-... id

Restore removes the edit/hide entry; deleting an added item removes it.

Content categories (see CATEGORY_POLICY for the full classification):
    tools        tools_reference.json             tools
    safety       safety_precautions.json          critical warnings, safety equipment
    spares       spare_parts_catalog.json         every catalogue section
    maintenance  <SUBSYSTEM>/data.json            maintenance tasks per frequency
    procedures   <SUBSYSTEM>/data.json            test procedures
"""
import copy
import json
import os
import re
import threading
import uuid
from datetime import datetime, timezone

import storage_resolver as storage
from file_safety import atomic_json

SCHEMA_VERSION = 1
FREQUENCIES = ("daily", "weekly", "monthly", "quarterly", "half_yearly", "annual")
SUBSYSTEMS = ("AAG", "ADPG", "CPR", "DAVC", "EC", "EDR", "EMCU", "PAU", "PCR", "TCU", "UPS")
MAX_TEXT = 4000
MAX_LIST = 50

# Where every Company dataset sits in the hierarchy.
CATEGORY_POLICY = {
    "tools": "Platform baseline + Ship override",
    "safety.critical_warnings": "Platform baseline + Ship override",
    "safety.safety_equipment_required": "Platform baseline + Ship override",
    "safety.first_aid_electric_shock": "Platform-only (ordered medical procedure)",
    "safety.general_safety_practices": "Platform-only",
    "spares catalogue": "Platform baseline + Ship override",
    "maintenance tasks": "Platform baseline + Ship override",
    "test procedures": "Platform baseline + Ship override",
    "startup procedures": "Platform-only (ordered energisation sequence)",
    "system specifications": "Platform-only (equipment design data)",
    "fault catalogue / approved answers": "Platform-only (AI routing and retrieval index)",
    "validation workflows, visual guides, audio": "Platform-only",
    "spares stock on hand, logbook, maintenance history, documents, videos, pictures": "Ship operational",
    "imported packages": "Imported read-only",
}


class Collection:
    def __init__(self, name, label, path, id_fields=(), name_field=None, title_fields=(), extra_fields=()):
        self.name, self.label, self.path = name, label, tuple(path)
        self.id_fields, self.name_field = tuple(id_fields), name_field
        self.title_fields = tuple(title_fields) or ((name_field,) if name_field else ())
        self.extra_fields = tuple(extra_fields)

    @property
    def id_field(self):
        return self.id_fields[0] if self.id_fields else None

    def identities(self, items):
        """Stable baseline id per item, in order. Duplicate names get #n."""
        seen, result = {}, []
        for item in items:
            value = None
            if isinstance(item, dict):
                value = next((str(item[key]) for key in self.id_fields if item.get(key) not in (None, "")), None)
                if value is None and self.name_field and item.get(self.name_field):
                    value = "name:" + "-".join(re.sub(r"[^a-z0-9]+", " ", str(item[self.name_field]).lower()).split())
            if value is None:
                result.append(None)
                continue
            count = seen.get(value, 0)
            seen[value] = count + 1
            result.append(value if count == 0 else value + "#" + str(count + 1))
        return result


# Spares page location -> catalogue section(s); qty is customizable everywhere.
SPARE_LOCATIONS = {
    "Critical onboard": ("critical_onboard",),
    "Base / depot": ("base_depot:",),
    "Special maintenance tools": ("special_tools",),
    "Workshop tools": ("workshop_tools",),
    "STE / ATE equipment": ("ste",),
    "Consumables & safety": ("consumables",),
}


def _spare_collections(document):
    spare = dict(extra_fields=("qty",))
    yield Collection("critical_onboard", "Critical onboard spares", ("critical_onboard_spares", "spares"), ("id",), title_fields=("item",), **spare)
    categories = ((document or {}).get("base_and_depot_spares") or {}).get("categories") or {}
    for key in sorted(categories) if isinstance(categories, dict) else ():
        label = " ".join(str(key).replace("_", " ").split()).title()
        yield Collection("base_depot:" + key, "Base / depot - " + label, ("base_and_depot_spares", "categories", key, "items"), ("item_id", "id"), title_fields=("description", "item"), **spare)
    yield Collection("special_tools", "Special maintenance tools", ("special_maintenance_tools", "tools"), ("id",), title_fields=("tool_name",), **spare)
    yield Collection("workshop_tools", "Workshop tools", ("maintenance_installation_and_workshop_tools", "tools"), ("id",), title_fields=("tool_name",), **spare)
    yield Collection("ste", "STE / ATE equipment", ("repair_facility_stes_and_ate", "test_equipment"), ("id",), title_fields=("equipment_name",), **spare)
    yield Collection("consumables", "Consumables & safety gear", ("consumables_and_safety_gear", "items"), ("id",), title_fields=("item_name",), **spare)


CATEGORIES = {
    "tools": {"label": "Tools & equipment", "documents": None,
              "collections": lambda doc: [Collection("tools", "Tools & equipment", ("tools",), ("id",), title_fields=("name",))]},
    "safety": {"label": "Safety checklist", "documents": None,
               "collections": lambda doc: [
                   Collection("critical_warnings", "Safety warnings", ("critical_warnings",), ("warning_id",), title_fields=("warning",)),
                   Collection("safety_equipment", "Safety equipment", ("safety_equipment_required",), name_field="equipment")]},
    "spares": {"label": "Spares catalogue", "documents": None, "collections": lambda doc: list(_spare_collections(doc))},
    "maintenance": {"label": "Maintenance tasks", "documents": SUBSYSTEMS,
                    "collections": lambda doc: [Collection(freq, freq.replace("_", "-").capitalize() + " tasks", ("maintenance_tasks", freq), ("task_id",), title_fields=("task_name",)) for freq in FREQUENCIES]},
    "procedures": {"label": "Test procedures", "documents": SUBSYSTEMS,
                   "collections": lambda doc: [Collection("test_procedures", "Test procedures", ("test_procedures",), ("test_id",), title_fields=("test_name",))]},
}

_lock = threading.RLock()
_cache = {}


class OverrideError(ValueError):
    pass


def _now():
    return datetime.now(timezone.utc).isoformat()


def _file(category):
    if category not in CATEGORIES:
        raise OverrideError("Unknown ship content category")
    return storage.path("overrides") / (category + ".json")


def _document_key(category, document):
    documents = CATEGORIES[category]["documents"]
    if documents is None:
        if document not in (None, ""):
            raise OverrideError("This category has no per-subsystem documents")
        return ""
    code = str(document or "").strip().upper()
    if code not in documents:
        raise OverrideError("Choose a known subsystem")
    return code


def _empty(category):
    return {"schema_version": SCHEMA_VERSION, "category": category, "entries": []}


def _validate(category, data):
    if (not isinstance(data, dict) or data.get("schema_version") != SCHEMA_VERSION or data.get("category") != category
            or not isinstance(data.get("entries"), list)):
        raise OverrideError("Ship customization store requires recovery")
    keys = set()
    for entry in data["entries"]:
        if (not isinstance(entry, dict) or entry.get("action") not in ("edit", "hide", "add")
                or not isinstance(entry.get("fields"), dict) or not isinstance(entry.get("collection"), str)):
            raise OverrideError("Ship customization store requires recovery")
        key = (entry.get("document", ""), entry["collection"], entry.get("baseline_id") or entry.get("item_id"))
        if key in keys:
            raise OverrideError("Ship customization store requires recovery")
        keys.add(key)
    return data


def load(category):
    """Current entries for a category. Missing file = no customization."""
    path = _file(category).path()
    try:
        stat = os.stat(path)
    except FileNotFoundError:
        return _empty(category)
    marker = (str(path), stat.st_mtime_ns, stat.st_size)
    cached = _cache.get(category)
    if cached and cached[0] == marker:
        return copy.deepcopy(cached[1])
    with open(path, "r", encoding="utf-8") as handle:
        try:
            data = json.load(handle)
        except ValueError:
            raise OverrideError("Ship customization store requires recovery") from None
    _validate(category, data)
    _cache[category] = (marker, data)
    return copy.deepcopy(data)


def _save(category, data):
    _validate(category, data)
    atomic_json(_file(category), data)
    _cache.pop(category, None)


def local_ship():
    """{'ship_id', 'display_name'} of the registered ship, or None."""
    try:
        current = storage.state()
    except Exception:
        return None
    if current.get("mode") != "managed" or not current.get("active_ship_id"):
        return None
    from platform_metadata import Repository
    with Repository().connection() as db:
        row = db.execute("SELECT ship_id,display_name FROM ships WHERE ship_id=?", (current["active_ship_id"],)).fetchone()
    return {"ship_id": row["ship_id"], "display_name": row["display_name"]} if row else None


def _local_provenance(entry, change, ship):
    return {"source": "local", "change": change, "ship_name": (ship or {}).get("display_name") or "This installation",
            "override_id": entry["override_id"], "baseline_id": entry.get("baseline_id"),
            "updated_at": entry.get("updated_at"), "updated_by": entry.get("updated_by")}


def _get_list(document, path):
    value = document
    for step in path:
        if not isinstance(value, dict):
            return None
        value = value.get(step)
    return value if isinstance(value, list) else None


def _set_list(document, path, items):
    value = document
    for step in path[:-1]:
        if not isinstance(value.get(step), dict):
            value[step] = {}
        value = value[step]
    value[path[-1]] = items


def apply(category, document, data, *, annotate="all", include_hidden=False, entries=None):
    """Effective content for one Company document.

    annotate: "all" marks every item with _provenance, "local" marks only
    ship-changed items (Default is then implied), None adds nothing.
    include_hidden keeps hidden baseline items (marked _hidden) for editors.
    """
    if not isinstance(data, dict):
        return data
    document = _document_key(category, document)
    if entries is None:
        entries = load(category)["entries"]
    entries = [entry for entry in entries if entry.get("document", "") == document]
    result = copy.deepcopy(data)
    if not entries and annotate != "all":
        return result
    ship = local_ship() if entries else None
    for collection in CATEGORIES[category]["collections"](data):
        items = _get_list(result, collection.path)
        mine = [entry for entry in entries if entry["collection"] == collection.name]
        if items is None and not any(entry["action"] == "add" for entry in mine):
            continue
        items = items or []
        by_baseline = {entry["baseline_id"]: entry for entry in mine if entry["action"] in ("edit", "hide")}
        effective = []
        for item, identity in zip(items, collection.identities(items)):
            entry = by_baseline.get(identity) if identity else None
            if not isinstance(item, dict):
                effective.append(item)
                continue
            if entry and entry["action"] == "hide":
                if include_hidden:
                    effective.append({**item, "_hidden": True, "_id": identity,
                                      "_provenance": _local_provenance(entry, "hidden", ship)})
                continue
            if entry:
                merged = {**item, **entry["fields"]}
                for key in collection.id_fields:
                    if key in item:
                        merged[key] = item[key]
                if annotate:
                    merged["_provenance"] = _local_provenance(entry, "edited", ship)
                if include_hidden:
                    merged["_id"] = identity
                effective.append(merged)
                continue
            plain = dict(item)
            if annotate == "all":
                plain["_provenance"] = {"source": "default"}
            if include_hidden:
                plain["_id"] = identity
            effective.append(plain)
        for entry in mine:
            if entry["action"] != "add":
                continue
            added = dict(entry["fields"])
            if collection.id_field:
                added[collection.id_field] = entry["item_id"]
            if annotate:
                added["_provenance"] = _local_provenance(entry, "added", ship)
            if include_hidden:
                added["_id"] = entry["item_id"]
            effective.append(added)
        _set_list(result, collection.path, effective)
    return result


def effective(category, document, data, annotate="local", **options):
    """apply() for page readers: only ship-changed items carry _provenance
    (an item without it is a Company default), and a damaged override store
    never hides Company content."""
    try:
        return apply(category, document, data, annotate=annotate, **options)
    except (OverrideError, OSError, storage.StorageError):
        import logging
        logging.getLogger("ship_overrides").warning("Ship customization for %s could not be applied", category, exc_info=True)
        return copy.deepcopy(data)


# ---- editing -----------------------------------------------------------

def _collection(category, data, name):
    collection = next((item for item in CATEGORIES[category]["collections"](data) if item.name == name), None)
    if collection is None:
        raise OverrideError("Unknown content section")
    return collection


def _sample_items(collection, data, category=None):
    """Company items describing a section's fields. A still-empty per-subsystem
    section (e.g. no weekly tasks yet) uses its sibling sections, which share
    one schema."""
    items = _get_list(data, collection.path) or []
    if not items and category and CATEGORIES[category]["documents"]:
        items = [item for sibling in CATEGORIES[category]["collections"](data) for item in _get_list(data, sibling.path) or []]
    return [item for item in items if isinstance(item, dict)]


def _field_names(collection, data, category=None):
    """Fields a ship may change: those used by the Company items in this section."""
    names = []
    for item in _sample_items(collection, data, category):
        if isinstance(item, dict):
            for key in item:
                if key not in names and key not in collection.id_fields and not key.startswith("_"):
                    names.append(key)
    for key in collection.title_fields[:1]:
        if key not in names:
            names.insert(0, key)
    if collection.name_field and collection.name_field not in names:
        names.insert(0, collection.name_field)
    for key in collection.extra_fields:
        if key not in names:
            names.append(key)
    return names


def field_specs(collection, data, category=None):
    specs = []
    samples = _sample_items(collection, data, category)
    for name in _field_names(collection, data, category):
        sample = next((item[name] for item in samples if name in item), "")
        kind = "list" if isinstance(sample, list) else "number" if isinstance(sample, (int, float)) and not isinstance(sample, bool) else "text"
        specs.append({"name": name, "label": name.replace("_", " ").capitalize(), "type": kind,
                      "required": name in collection.title_fields[:1] or name == collection.name_field})
    return specs


def _clean_fields(collection, data, fields, *, adding, category=None):
    if not isinstance(fields, dict) or not fields:
        raise OverrideError("Enter at least one field")
    allowed = set(_field_names(collection, data, category))
    clean = {}
    for key, value in fields.items():
        if key not in allowed:
            raise OverrideError("This field cannot be customized: " + str(key)[:40])
        if isinstance(value, bool):
            raise OverrideError("Field values must be text, numbers or lists of text")
        if isinstance(value, str):
            value = value.strip()
            if len(value) > MAX_TEXT or any(ord(char) < 32 and char not in "\n\t" for char in value):
                raise OverrideError("Field text is too long or contains control characters")
        elif isinstance(value, (int, float)):
            if value != value or abs(value) > 10 ** 9:
                raise OverrideError("Enter a reasonable number")
        elif isinstance(value, list):
            if len(value) > MAX_LIST or any(not isinstance(part, str) or len(part) > MAX_TEXT for part in value):
                raise OverrideError("Lists may hold up to 50 short text values")
            value = [part.strip() for part in value if part.strip()]
        else:
            raise OverrideError("Field values must be text, numbers or lists of text")
        clean[key] = value
    title = collection.name_field or (collection.title_fields[0] if collection.title_fields else None)
    if adding and title and not str(clean.get(title) or "").strip():
        raise OverrideError("Enter a " + title.replace("_", " ") + " for the new item")
    if not adding and title and title in clean and not str(clean[title]).strip():
        raise OverrideError("The " + title.replace("_", " ") + " cannot be empty")
    return clean


def _baseline_ids(collection, data):
    return {identity for identity in collection.identities(_get_list(data, collection.path) or []) if identity}


def _mutate(category, document, data, collection_name, actor, change):
    document = _document_key(category, document)
    collection = _collection(category, data, collection_name)
    with _lock:
        store = load(category)
        entry = change(store["entries"], document, collection)
        _save(category, store)
    return entry


def add_item(category, document, data, collection_name, fields, actor):
    def change(entries, document, collection):
        clean = _clean_fields(collection, data, fields, adding=True, category=category)
        entry = {"override_id": str(uuid.uuid4()), "document": document, "collection": collection.name,
                 "action": "add", "item_id": "SHIP-" + uuid.uuid4().hex[:10].upper(), "baseline_id": None,
                 "fields": clean, "updated_at": _now(), "updated_by": actor}
        entries.append(entry)
        return entry
    return _mutate(category, document, data, collection_name, actor, change)


def edit_item(category, document, data, collection_name, item_id, fields, actor):
    def change(entries, document, collection):
        clean = _clean_fields(collection, data, fields, adding=False, category=category)
        same = [e for e in entries if e.get("document", "") == document and e["collection"] == collection.name]
        added = next((e for e in same if e["action"] == "add" and e["item_id"] == item_id), None)
        if added:
            added["fields"] = {**added["fields"], **clean}
            added.update(updated_at=_now(), updated_by=actor)
            _clean_fields(collection, data, added["fields"], adding=True, category=category)
            return added
        if item_id not in _baseline_ids(collection, data):
            raise OverrideError("That item is not in this section")
        existing = next((e for e in same if e.get("baseline_id") == item_id), None)
        if existing and existing["action"] == "hide":
            raise OverrideError("Restore this hidden item before editing it")
        if existing:
            existing["fields"] = {**existing["fields"], **clean}
            existing.update(updated_at=_now(), updated_by=actor)
            return existing
        entry = {"override_id": str(uuid.uuid4()), "document": document, "collection": collection.name,
                 "action": "edit", "baseline_id": item_id, "fields": clean, "updated_at": _now(), "updated_by": actor}
        entries.append(entry)
        return entry
    return _mutate(category, document, data, collection_name, actor, change)


def hide_item(category, document, data, collection_name, item_id, actor):
    def change(entries, document, collection):
        if item_id not in _baseline_ids(collection, data):
            raise OverrideError("Only Company items can be hidden; delete a ship-added item instead")
        existing = next((e for e in entries if e.get("document", "") == document and e["collection"] == collection.name
                         and e.get("baseline_id") == item_id), None)
        if existing:
            entries.remove(existing)
        entry = {"override_id": str(uuid.uuid4()), "document": document, "collection": collection.name,
                 "action": "hide", "baseline_id": item_id, "fields": {}, "updated_at": _now(), "updated_by": actor}
        entries.append(entry)
        return entry
    return _mutate(category, document, data, collection_name, actor, change)


def restore_item(category, document, data, collection_name, item_id, actor):
    """Remove a ship edit/hide (Company version returns) or delete a ship-added item."""
    def change(entries, document, collection):
        match = next((e for e in entries if e.get("document", "") == document and e["collection"] == collection.name
                      and (e.get("baseline_id") == item_id or (e["action"] == "add" and e.get("item_id") == item_id))), None)
        if match is None:
            raise OverrideError("This item has no ship customization")
        entries.remove(match)
        return {**match, "removed": True}
    return _mutate(category, document, data, collection_name, actor, change)


def set_spare_quantity(data, part_id, location, quantity, actor):
    """The Spares page quantity editor, stored as a ship override of the
    catalogue item. The Company catalogue file is never written."""
    prefixes = SPARE_LOCATIONS.get(location)
    if prefixes is None:
        raise OverrideError("Unknown spare catalogue section")
    part_id = str(part_id)
    entries = load("spares")["entries"]
    matches = []
    for collection in CATEGORIES["spares"]["collections"](data):
        if not any(collection.name == prefix or (prefix.endswith(":") and collection.name.startswith(prefix)) for prefix in prefixes):
            continue
        if part_id in _baseline_ids(collection, data):
            matches.append(collection.name)
        if any(e["action"] == "add" and e["collection"] == collection.name and e["item_id"] == part_id for e in entries):
            matches.append(collection.name)
    if len(matches) != 1:
        raise OverrideError("Spare part not found in the selected catalogue section")
    edit_item("spares", "", data, matches[0], part_id, {"qty": quantity}, actor)
    return quantity


def count():
    total = 0
    for category in CATEGORIES:
        try:
            total += len(load(category)["entries"])
        except (OverrideError, OSError, storage.StorageError):
            continue
    return total
