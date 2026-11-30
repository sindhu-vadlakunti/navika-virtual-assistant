"""Explicit content classification and immutable, hash-checked default versions."""
import hashlib
import json
import os
import shutil
import sqlite3
import uuid
import tempfile
from pathlib import Path
from platform_metadata import Repository, now
import storage_resolver as storage
import storage_runtime
from file_safety import atomic_json, restrict_file

CLASSES = {"published", "revision", "ship", "company", "runtime", "quarantine"}
DIRECT = {spec[2]: (key, spec[0], spec[1]) for key, spec in storage.SPECS.items() if key not in ("image_base", "dataset")}
DIRECTORIES = {"media/uploaded_documents": "document_files", "media/logbook_videos": "logbook_media",
               "media/procedure_videos": "videos", "media/video_thumbnails": "video_thumbnails",
               "media/screenshots/quest-cast": "screenshots", "media/recordings/quest-cast": "recordings",
               "media/validation_evidence": "evidence", "media/tts_cache": "tts_cache", "media/reports": "reports",
               "data/vector_db": "vector_db", "data/.backups": "reference_backups", "Logo": "branding",
               "data/ship_overrides": "overrides",
               "web/assets/spare-parts": "spare_images"}
JSON_SHAPES = {
 "users": {"users": list}, "documents": {"files": list, "next_id": int}, "logbook": {"entries": list},
 "maintenance": {'initialized': bool, 'tasks': dict}, "stock": {"tracking_started": str, "stock": dict, "movements": list, "logbook_applied": dict},
 "conversations": {"conversations": list}, "video_index": {"videos": dict, "tags": dict, "folders": dict},
 "devices": {"devices": dict}, "visual_transport": {"sessions": dict, "events": dict},
 "visual_guides": {"sessions": dict}, "validation": {"sessions": dict}
}

# Reference approval and migration inventory are deliberately bounded to
# operational data. Company defaults, security material, caches, and recovery
# data are served from their shared roots and must never become ship-owned.
OPERATIONAL_STORES = (
    "users", "documents", "logbook", "maintenance", "stock", "conversations",
    "video_index", "devices", "visual_transport", "visual_guides", "validation",
)
OPERATIONAL_MEDIA = (
    "media/logbook_videos",
    "media/screenshots/quest-cast", "media/recordings/quest-cast",
    "media/validation_evidence", "media/reports", "media/imports-unbound",
    "media/import-inbox-unbound", "media/import-work-unbound",
)
PROTECTED_INVENTORY_PREFIXES = (
    "data/.backups/", "NAVIKA_DATA/backups/", "NAVIKA_DATA/quarantine/",
    ".git/", ".venv/", "node_modules/", "ollama_models/", "huggingface/",
    "stt_models/", "models/", "media/tts_cache/", "data/vector_db/",
    "media/video_thumbnails/", "__pycache__/", ".pytest_cache/",
)
SHARED_REFERENCE_KEYS = {
    "company_credential", "settings", "audit", "vector_db", "reference_backups",
    "faults", "spare_catalog", "parts", "component_catalog",
    "subsystem_names", "workflows", "audio_manifest", "pronunciation", "branding",
    "spare_images", "fault_excel",
}

def sha(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as file:
        while block := file.read(1024 * 1024):
            digest.update(block)
    return digest.hexdigest()

def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()

def walk(root):
    root = Path(root)
    if not root.exists():
        return []
    storage.checked(root, root)
    files = []
    for current, directories, names in os.walk(root, followlinks=False):
        for name in directories + names:
            storage.checked(Path(current) / name, root)
        for name in names:
            path = Path(current) / name
            files.append(path)
    return sorted(files)

def tree_manifest(root):
    root = Path(root)
    return [{"path": path.relative_to(root).as_posix(), "size": path.stat().st_size, "sha256": sha(path)} for path in walk(root)]

def directory_manifest(root):
    root = Path(root)
    walk(root)  # Validate reparse points before walking directories.
    return sorted(path.relative_to(root).as_posix() for path in root.rglob('*') if path.is_dir()) if root.exists() else []

def verify_tree(root, manifest):
    actual = tree_manifest(root)
    expected_by_path = {row["path"]: row for row in manifest}
    actual_by_path = {row["path"]: row for row in actual}
    if actual_by_path != expected_by_path:
        missing = sorted(set(expected_by_path) - set(actual_by_path))
        extra = sorted(set(actual_by_path) - set(expected_by_path))
        changed = sorted(path for path in set(expected_by_path) & set(actual_by_path)
                         if expected_by_path[path] != actual_by_path[path])
        raise ValueError(f"Stored files do not match their verified inventory (missing={missing}, extra={extra}, changed={changed})")

def safe_copy(source, target):
    source, target = Path(source), Path(target)
    storage.checked(source, source.parent)
    storage.checked(target, storage.persistent_root(), writing=True)
    storage.guard_write(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists():
        if sha(source) != sha(target):
            raise ValueError("Recovery destination already contains different data")
        return
    # Exclusive allocation prevents a retry/collision from replacing unrelated bytes.
    temporary = target.parent / ('.navika-copy-' + uuid.uuid4().hex + '.tmp')
    storage.checked(temporary, target.parent, writing=True)
    try:
        with temporary.open('xb') as output, source.open('rb') as input:
            restrict_file(temporary)
            shutil.copyfileobj(input, output, 1024 * 1024)
            output.flush()
            os.fsync(output.fileno())
        if sha(source) != sha(temporary):
            raise OSError('Copy verification failed')
        if os.name == 'nt':
            os.rename(temporary, target)  # Windows rename never replaces an existing target.
        else:
            os.link(temporary, target)
    finally:
        temporary.unlink(missing_ok=True)
    if sha(source) != sha(target):
        raise OSError("Copy verification failed")

def locate(relative):
    if relative in DIRECT:
        return DIRECT[relative]
    for prefix, key in sorted(DIRECTORIES.items(), key=lambda item: -len(item[0])):
        if relative.startswith(prefix + "/"):
            scope, destination, _ = storage.SPECS[key]
            return key, scope, destination + "/" + relative[len(prefix) + 1:]
    if relative.startswith("data/Processed_Dataset/"):
        tail = relative[len("data/Processed_Dataset/"):]
        return "dataset", "company", "revisions/data/Processed_Dataset/" + tail
    return None

def validate_json(path, key):
    data = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    if key in JSON_SHAPES:
        required = JSON_SHAPES[key]
        if not isinstance(data, dict) or any(name not in data or not isinstance(data[name], kind) for name, kind in required.items()):
            raise ValueError("Invalid " + key + " store schema")
    if key == "stock":
        if any(isinstance(value, bool) or not str(value).isdigit() for value in data["stock"].values()):
            raise ValueError("Invalid stock quantity; recovery is required")
        if any(not isinstance(row, dict) for row in data["movements"]) or any(not isinstance(row, dict) for row in data["logbook_applied"].values()):
            raise ValueError("Invalid stock history")
    if key == "users":
        names = [user.get("username") for user in data["users"]]
        if len(names) != len(set(names)) or any(not isinstance(name, str) or not name for name in names):
            raise ValueError("Invalid/duplicate legacy usernames")
        if any(user.get("role") not in ("user", "admin", "ship_superadmin") or not isinstance(user.get("password"), str) for user in data["users"]):
            raise ValueError("Invalid operational account")
    if key == "logbook":
        ids = [row.get("id", row.get("ser")) for row in data["entries"]]
        if len(ids) != len(set(str(value) for value in ids)):
            raise ValueError("Duplicate Logbook identity/serial")
    if key == "conversations":
        ids = [row.get("id") for row in data["conversations"]]
        if len(ids) != len(set(ids)) or any(not value for value in ids):
            raise ValueError("Invalid conversation identities")
    return data

def _shared_default_counts(root):
    """Read the existing shared catalogues without copying or reclassifying them."""
    dataset = storage.persistent_root() / "company" / "revisions" / "data" / "Processed_Dataset"
    if not dataset.exists():
        dataset = root / "data" / "Processed_Dataset"
    tools_path = dataset / "tools_reference.json"
    tools = json.loads(tools_path.read_text(encoding="utf-8-sig")) if tools_path.is_file() else {}
    spare_path = storage.persistent_root() / "company" / "revisions" / "data" / "spare_parts_catalog.json"
    if not spare_path.is_file():
        spare_path = root / "data" / "spare_parts_catalog.json"
    spares = json.loads(spare_path.read_text(encoding="utf-8-sig")) if spare_path.is_file() else {}
    image_root = dataset / "3d asr images" / "3d asr images" / "images"
    image_count = sum(path.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp"} for path in walk(image_root))
    document_index = storage.persistent_root() / "company" / "revisions" / "documents" / "index.json"
    document_count = 1 + len(json.loads(document_index.read_text(encoding="utf-8")).get("files", [])) if document_index.is_file() else 0
    video_index = storage.persistent_root() / "company" / "revisions" / "data" / "default_video_library.json"
    videos = json.loads(video_index.read_text(encoding="utf-8")) if video_index.is_file() else {}
    video_root = storage.persistent_root() / "company" / "revisions" / "media" / "procedure_videos"
    return {
        "tools": len(tools.get("tools", [])) if isinstance(tools, dict) else 0,
        "spares": int(spares.get("total_items_count", 0)) if isinstance(spares, dict) else 0,
        "images": image_count,
        "documents": document_count,
        "videos": len(videos.get("videos", {})) if video_root.is_dir() else 0,
        "processed_dataset_files": len(walk(dataset)),
    }


def _shared_default_paths(root):
    """Paths already owned by the Platform and therefore excluded from ship inventory."""
    dataset = storage.persistent_root() / "company" / "revisions" / "data" / "Processed_Dataset"
    shared_videos = storage.persistent_root() / "company" / "revisions" / "media" / "procedure_videos"
    document_index = storage.persistent_root() / "company" / "revisions" / "documents" / "index.json"
    default_document_names = set()
    if document_index.is_file():
        try:
            index = json.loads(document_index.read_text(encoding="utf-8"))
            default_document_names = {str(row.get("filename")) for row in index.get("files", []) if row.get("filename")}
        except (OSError, ValueError):
            raise ValueError("Shared document index is unreadable; stop and repair it before registration")
    return dataset, shared_videos, default_document_names


def _operational_candidates(root):
    candidates = []
    for key in OPERATIONAL_STORES:
        relative = storage.SPECS[key][2]
        path = storage.child(root, relative)
        if path.is_file():
            try:
                value = validate_json(path, key)
                collections = JSON_SHAPES.get(key, {})
                populated = any(value.get(name) for name in collections)
            except (OSError, ValueError, json.JSONDecodeError):
                raise ValueError("Operational store is invalid; preserve it and use the recovery workflow")
            if populated:
                candidates.append(path)
    for name in OPERATIONAL_MEDIA:
        candidates.extend(path for path in walk(root / name) if path.name != ".gitkeep")
    # Ship-level customizations and newly added reference images are ship data.
    candidates.extend(walk(root / "data" / "ship_overrides"))
    dataset, shared_videos, default_document_names = _shared_default_paths(root)
    for path in walk(root / "data" / "Processed_Dataset"):
        if path.suffix.lower() not in {".png", ".jpg", ".jpeg", ".webp"}:
            continue  # JSON/catalogue files are shared Platform references.
        if (dataset / path.relative_to(root / "data" / "Processed_Dataset")).is_file():
            continue  # Same path exists in the shared revision, including local edits.
        candidates.append(path)
    for path in walk(root / "media" / "procedure_videos"):
        if path.name == ".gitkeep":
            continue
        relative = path.relative_to(root / "media" / "procedure_videos")
        if (shared_videos / relative).is_file():
            continue  # Shared default video; the shared copy remains authoritative.
        candidates.append(path)
    for path in walk(root / "media" / "uploaded_documents"):
        if path.name == ".gitkeep":
            continue
        if path.name in default_document_names:
            continue  # Promoted default document file.
        candidates.append(path)
    device_file = root / storage.SPECS["devices"][2]
    if device_file.is_file():
        candidates.append(device_file)
    return sorted(path for path in set(candidates) if path.name != ".gitkeep")


def _inventory_dry_run(root, entries):
    categories = {}
    for row in entries:
        name = row["resource"] or "operational_uploads"
        bucket = categories.setdefault(name, {"files": 0, "bytes": 0})
        bucket["files"] += 1
        bucket["bytes"] += row["size"]
    copied = sum(row["size"] for row in entries)
    return {
        "categories": categories,
        "actions": {
            "staged_and_hash_verified": {"files": len(entries), "bytes": copied},
            "verified_backup_before_activation": {"files": len(entries), "bytes": copied},
            "copied_to_ship_after_approval": {"files": len(entries), "bytes": copied},
            "source_files_deleted": 0,
            "shared_default_files_copied": 0,
        },
        "shared_defaults": _shared_default_counts(root),
        "kept_untouched": [
            "Platform Tools, Spares, Images, Documents and Videos",
            "data/Processed_Dataset and other shared reference content",
            "PlatformAdmin credential and Platform settings/audit",
            "All backup/quarantine folders, tts_cache, model folders and caches",
            "Shared NAVIKA_DATA/company/runtime/library_index.sqlite3 (retrieval index is company-wide; ships do not need a copy)",
        ],
        "note": "Only operational ship data is staged, hash-verified, backed up and copied into the ship. Source files remain in place.",
    }


def inventory():
    root = storage.legacy_root()
    entries = []
    for path in _operational_candidates(root):
        relative = path.relative_to(root).as_posix()
        if relative == "backend/.superadmin.json" or relative.startswith(PROTECTED_INVENTORY_PREFIXES):
            continue
        resource = locate(relative)
        key = resource[0] if resource else None
        if key in SHARED_REFERENCE_KEYS:
            continue
        classification = "runtime" if key in ("devices", "visual_transport", "visual_guides", "validation", "evidence") else "ship"
        validation = None
        if key in JSON_SHAPES and relative == storage.SPECS[key][2] and path.suffix.lower() == ".json":
            value = validate_json(path, key)
            validation = {"root": type(value).__name__, "collections": {name: len(value[name]) for name in JSON_SHAPES[key] if isinstance(value.get(name), (list, dict))}}
        entries.append({"path": relative, "size": path.stat().st_size, "sha256": sha(path), "resource": key,
                        "suggested": classification, "classification": classification,
                        "validation": validation, "inventory_role": "operational"})
    entries.sort(key=lambda row: row["path"])
    return {"files": entries, "inventory_id": digest(entries), "dry_run": _inventory_dry_run(root, entries),
            "note": "Shared defaults and protected data are kept outside the ship inventory."}

def approve(plan, decisions):
    files = []
    known = {row["path"] for row in plan["files"]}
    if set(decisions) - known:
        raise ValueError("Classification contains a path outside the inventory")
    for entry in plan["files"]:
        row = dict(entry)
        if row.get("inventory_role") != "operational" or row.get("path") == "backend/.superadmin.json":
            raise ValueError("Only operational ship files can be approved in a migration inventory")
        if row.get("resource") in SHARED_REFERENCE_KEYS or row.get("path", "").startswith(PROTECTED_INVENTORY_PREFIXES):
            raise ValueError("Shared defaults and protected files cannot be approved as ship data")
        classification = decisions.get(row["path"], row["classification"])
        if classification not in CLASSES:
            raise ValueError("Classify ambiguous legacy file: " + row["path"])
        key = row["resource"]
        if key in JSON_SHAPES and classification not in (row["classification"],):
            raise ValueError("Operational store classification cannot change")
        if key in ("company_credential", "settings", "audit", "vector_db", "reference_backups") and classification != "company":
            raise ValueError("Company security/configuration must remain company-owned")
        if classification in ("ship", "runtime") and locate(row["path"]) is None:
            raise ValueError("Unknown file needs an explicit quarantine or reference classification")
        if classification == "published" and key in JSON_SHAPES:
            raise ValueError("Operational data cannot become a published default")
        if row['classification'] in ('ship','runtime') and classification not in (row['classification'],'quarantine'):
            raise ValueError('Operational files cannot become company references or published defaults')
        if key and storage.SPECS[key][0] == 'company' and key not in ('company_credential','settings','audit','vector_db','reference_backups') and classification in ('ship','runtime'):
            if key != 'dataset' or Path(row['path']).suffix.lower() == '.json':
                raise ValueError('Reference data requires published/revision/company/quarantine classification')
        required_reference = key in ('faults','spare_catalog','parts','component_catalog','subsystem_names','workflows','audio_manifest','pronunciation','fault_excel') or (key == 'dataset' and (Path(row['path']).name in ('safety_precautions.json','tools_reference.json','system_specifications.json','data.json')))
        if required_reference and classification == 'quarantine':
            raise ValueError('An existing application reference must be retained as a company revision or published content')
        row["classification"] = classification
        files.append(row)
    return {"files": files, "inventory_id": plan["inventory_id"], "approval_id": digest(files)}

def publish(approved, source_root):
    repo = Repository()
    repo.initialize()
    version = str(uuid.uuid5(uuid.UUID(repo.state()['installation_id']), approved['approval_id']))
    with repo.connection() as db:
        existing_version = db.execute('SELECT status FROM published_versions WHERE version_id=?', (version,)).fetchone()
    if existing_version and existing_version['status'] == 'ready':
        verify_defaults()
        return version
    root = storage.child(storage.persistent_root() / "defaults" / "published", version)
    root.mkdir(parents=True, exist_ok=True)
    with repo.transaction() as db:
        db.execute("INSERT OR IGNORE INTO published_versions VALUES(?,?,'','building')", (version, now()))
    entries = []
    with storage.internal():
        for row in approved["files"]:
            if row["classification"] == "published":
                source = storage.child(source_root, row["path"])
                if sha(source) != row["sha256"]:
                    raise ValueError("Approved source changed before publication")
                target = storage.child(root / "files", row["path"])
                safe_copy(source, target)
                entries.append({"path": row["path"], "size": row["size"], "sha256": row["sha256"]})
        manifest = {"version_id": version, "created_at": now(), "files": entries, "approval_id": approved["approval_id"]}
        if (root / 'manifest.json').exists():
            existing = json.loads((root / 'manifest.json').read_text(encoding='utf-8'))
            if existing['approval_id'] != approved['approval_id'] or existing['files'] != entries:
                raise ValueError('Published version collision; recovery is required')
        else:
            atomic_json(root / "manifest.json", manifest)
        verify_tree(root / 'files', entries)
    with repo.transaction() as db:
        db.execute("UPDATE published_versions SET manifest_sha256=?,status='ready' WHERE version_id=?", (sha(root / 'manifest.json'), version))
    return version

@storage_runtime.serialized
def initialize_references(inventory_id, decisions):
    """Explicit first-install reference approval, never an implicit migration."""
    import storage_runtime
    import ship_registry
    repo = Repository()
    repo.initialize()
    if repo.state()['mode'] != 'legacy' or ship_registry.legacy_has_operational_data():
        raise ValueError('Existing operational installation requires migration rehearsal')
    with storage_runtime.quiesce():
        plan = inventory()
        if plan['inventory_id'] != inventory_id:
            raise ValueError('Reference inventory changed; review it again')
        if plan['files']:
            raise ValueError('Operational files require the verified migration preparation flow')
        approved = approve(plan, decisions)
        ship_registry.company_bootstrap()
        version = publish(approved, storage.legacy_root())
        with repo.transaction() as db:
            db.execute("INSERT INTO platform_values VALUES('reference_ready','true') ON CONFLICT(key) DO UPDATE SET value='true'")
        return {'published_version': version}

def verify_defaults():
    repo = Repository()
    if not repo.exists():
        return []
    with repo.connection() as db:
        versions = [dict(row) for row in db.execute("SELECT * FROM published_versions WHERE status='ready'")]
    for version in versions:
        root = storage.child(storage.persistent_root() / "defaults" / "published", version["version_id"])
        if sha(root / "manifest.json") != version["manifest_sha256"]:
            raise ValueError("Published default manifest integrity failed")
        manifest = json.loads((root / "manifest.json").read_text(encoding='utf-8'))
        verify_tree(root / "files", manifest["files"])
    return versions

