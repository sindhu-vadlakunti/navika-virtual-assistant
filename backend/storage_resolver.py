"""Authoritative logical storage map. Importing this module never initializes or migrates storage."""
import contextvars
import os
import stat
import threading
import uuid
from contextlib import contextmanager
from pathlib import Path, PureWindowsPath

PROJECT_ROOT = Path(__file__).resolve().parent.parent
_candidate = contextvars.ContextVar("navika_candidate_ship", default=None)
_internal = contextvars.ContextVar("navika_storage_internal", default=False)
_lease = contextvars.ContextVar("navika_storage_lease", default=False)
_epoch = contextvars.ContextVar("navika_storage_epoch", default=None)
_process_generation = None
_process_lock = threading.Lock()

# One map owns both managed locations and verified legacy module locations.
SPECS = {
 "users": ("ship", "accounts/users.json", "data/users.json"),
 "documents": ("ship", "documents/index.json", "data/documents.json"),
 "document_files": ("ship", "documents/files", "media/uploaded_documents"),
 "logbook": ("ship", "logbook/records.json", "data/logbook.json"),
 "logbook_media": ("ship", "logbook/media", "media/logbook_videos"),
 "maintenance": ("ship", "maintenance/state.json", "data/maintenance_schedule.json"),
 "stock": ("ship", "stock/state.json", "data/spares_stock.json"),
 "conversations": ("ship", "conversations/records.json", "data/conversations.json"),
 "video_index": ("ship", "videos/index.json", "data/video_library.json"),
 "videos": ("ship", "videos/files", "media/procedure_videos"),
 "video_thumbnails": ("ship", "videos/thumbnails", "media/video_thumbnails"),
 "image_base": ("ship", "images", "data"),
 "screenshots": ("ship", "captures/screenshots", "media/screenshots/quest-cast"),
 "recordings": ("ship", "captures/recordings", "media/recordings/quest-cast"),
 "devices": ("ship", "runtime/device_credentials.json", "backend/.devices.json"),
 "visual_transport": ("ship", "runtime/visual_transport.json", "data/visual_transport.json"),
 "visual_guides": ("ship", "runtime/visual_guide_sessions.json", "data/visual_guide_sessions.json"),
 "validation": ("ship", "runtime/validation_sessions.json", "data/validation_sessions.json"),
 "evidence": ("ship", "runtime/validation_evidence", "media/validation_evidence"),
 "tts_cache": ("ship", "runtime/tts_cache", "media/tts_cache"),
 "reports": ("ship", "reports", "media/reports"),
 # Ship additions/overrides of Company reference content (ship_overrides.py).
 "overrides": ("ship", "overrides", "data/ship_overrides"),
 "imports": ("ship", "imports/published", "media/imports-unbound"),
 "import_inbox": ("ship", "imports/staging/inbox", "media/import-inbox-unbound"),
 "import_work": ("ship", "imports/staging/work", "media/import-work-unbound"),
 "company_credential": ("company", "credentials/superadmin.json", "backend/.superadmin.json"),
 "company_conversations": ("company", "conversations/records.json", "data/company_conversations.json"),
 "settings": ("company", "site_settings.json", "data/site_settings.json"),
 "audit": ("company", "audit/events.jsonl", "data/audit_log.jsonl"),
 "reference_backups": ("company", "revision_backups", "data/.backups"),
 "dataset": ("company", "revisions/data/Processed_Dataset", "data/Processed_Dataset"),
 "faults": ("company", "revisions/data/fault_data.json", "data/fault_data.json"),
 "spare_catalog": ("company", "revisions/data/spare_parts_catalog.json", "data/spare_parts_catalog.json"),
 "parts": ("company", "revisions/parts.json", "parts.json"),
 "component_catalog": ("company", "revisions/data/navika_component_catalog.json", "data/navika_component_catalog.json"),
 "subsystem_names": ("company", "revisions/data/oculus_subsystem_names.json", "data/oculus_subsystem_names.json"),
 "workflows": ("company", "revisions/data/validation_workflows.json", "data/validation_workflows.json"),
 "audio_manifest": ("company", "revisions/data/visual_guide_audio_manifest.json", "data/visual_guide_audio_manifest.json"),
 "pronunciation": ("company", "revisions/data/tts_hinglish_pronunciation_overrides.json", "data/tts_hinglish_pronunciation_overrides.json"),
 "branding": ("company", "revisions/Logo", "Logo"),
 "spare_images": ("company", "revisions/web/assets/spare-parts", "web/assets/spare-parts"),
 "fault_excel": ("company", "revisions/data/Consolidated_Faults.xlsx", "data/Consolidated_Faults.xlsx"),
 "vector_db": ("company", "runtime/vector_db", "data/vector_db"),
}
SHIP_DIRECTORIES = ("accounts", "documents/files", "images/Processed_Dataset", "videos/files", "videos/thumbnails",
                    "logbook/media", "maintenance", "stock", "conversations", "captures/screenshots",
                    "captures/recordings", "reports", "runtime/tts_cache", "runtime/validation_evidence", "overrides")

class StorageError(ValueError):
    pass

def legacy_root():
    value = os.environ.get("NAVIKA_LEGACY_ROOT")
    return Path(value).absolute() if value else PROJECT_ROOT

def _reparse(path):
    try:
        value = path.lstat()
    except FileNotFoundError:
        return False
    return path.is_symlink() or bool(getattr(value, "st_file_attributes", 0) & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400))

def checked(path, root, writing=False):
    path, root = Path(path).absolute(), Path(root).absolute()
    if '..' in path.parts or '..' in root.parts:
        raise StorageError('Unnormalized storage paths are not allowed')
    if not path.is_relative_to(root):
        raise StorageError("Storage path leaves its approved root")
    for component in (path, *path.parents):
        if _reparse(component):
            raise StorageError("Symlink/junction/reparse storage is not allowed")
    if writing and path.exists() and path.is_file() and path.stat().st_nlink > 1:
        raise StorageError("Hard-linked writable storage is not allowed")
    return path

def persistent_root():
    raw = os.environ.get("NAVIKA_DATA_ROOT")
    root = Path(raw).absolute() if raw else PROJECT_ROOT / "NAVIKA_DATA"
    if raw and not Path(raw).is_absolute():
        raise StorageError("NAVIKA_DATA_ROOT must be an absolute persistent directory")
    if str(root).startswith('\\\\'):
        raise StorageError('Use a local persistent root; UNC/device roots are not supported')
    for component in root.parts[1:]:
        relative(component)
    if root == root.parent or root == legacy_root():
        raise StorageError("Unsafe persistent storage root")
    for reserved in ("data", "media", "backend", "web", "Logo", "Tools"):
        old = legacy_root() / reserved
        if root == old or root.is_relative_to(old):
            raise StorageError("Persistent storage overlaps a legacy/application directory")
    if legacy_root().is_relative_to(root):
        raise StorageError('Persistent storage cannot contain the application/legacy root')
    return checked(root, root)

def relative(value):
    raw = str(value)
    win = PureWindowsPath(raw)
    if win.drive or win.root or ":" in raw:
        raise StorageError("Rooted, drive, UNC and alternate-stream paths are not accepted")
    parts = raw.replace("\\", "/").split("/")
    if any(part in ("..", "", ".") or part.rstrip(' .') != part or any(c in part for c in '<>"|?*') or part.split('.')[0].upper() in {'CON','PRN','AUX','NUL', *('COM'+str(i) for i in range(1,10)), *('LPT'+str(i) for i in range(1,10))} for part in parts):
        raise StorageError("Unsafe relative storage path")
    return Path(*parts)

def ensure_root(root=None):
    """Explicit initialization only; never adopt or change ACLs on an unrelated directory."""
    import json
    from file_safety import restrict_file
    root = persistent_root() if root is None else checked(root, root)
    validate_root_ownership(root)
    marker = checked(Path(root) / 'storage_root.json', root)
    if marker.exists():
        value = json.loads(marker.read_text(encoding='utf-8'))
        if value.get('application') != 'NAVIKA' or value.get('layout_version') != 1:
            raise StorageError('Persistent root ownership/version is not recognized')
        uuid_text(value.get('installation_id'))
        return value
    if root.exists() and any(root.iterdir()):
        raise StorageError('Persistent root is not empty and has no NAVIKA ownership marker; preserve it and select a dedicated root')
    root.mkdir(parents=True, exist_ok=True)
    restrict_file(root)
    value = {'application':'NAVIKA','layout_version':1,'installation_id':str(uuid.uuid4())}
    with marker.open('x', encoding='utf-8', newline='\n') as output:
        json.dump(value, output, indent=2)
        output.flush()
        os.fsync(output.fileno())
    return value

def _import_payload_location(relative):
    """Payload copies are data, including their backup/quarantine mirrors."""
    parts = relative.parts
    if os.name == 'nt':
        parts = tuple(part.casefold() for part in parts)
    prefixes = []
    if len(parts) >= 3 and parts[0] == 'ships':
        prefixes = [('ships', parts[1], 'imports')]
    elif len(parts) >= 4 and parts[0] == 'quarantine' and parts[2] in ('ship', 'rejected_ship'):
        prefixes = [('quarantine', parts[1], parts[2], 'imports')]
    elif len(parts) >= 5 and parts[0] == 'backups' and parts[2:4] == ('ship', 'files'):
        prefixes = [('backups', parts[1], 'ship', 'files', 'imports')]
    if not prefixes:
        return False
    try:
        uuid_text(parts[1])
    except ValueError:
        return False
    return any(parts[:len(prefix)] == prefix for prefix in prefixes)


def validate_root_ownership(root):
    import json
    root = checked(root, root)
    for parent in root.parents:
        if (parent / 'storage_root.json').exists():
            raise StorageError('Persistent roots cannot be nested inside a NAVIKA-owned root')
    if not root.exists():
        return
    own = root / 'storage_root.json'
    identity = json.loads(own.read_text(encoding='utf-8')).get('installation_id') if own.is_file() else None
    for current, directories, files in os.walk(root, followlinks=False):
        for name in directories:
            checked(Path(current) / name, root)
        marker = Path(current) / 'storage_root.json'
        has_marker = any(name.casefold() == 'storage_root.json' for name in files) if os.name == 'nt' else 'storage_root.json' in files
        if marker == own or not has_marker:
            continue
        checked(marker, root)
        # Existing owned roots reserve these namespaces for untrusted package bytes.
        # Still walk/check directory reparse points; never parse payload markers.
        if identity and _import_payload_location(Path(current).relative_to(root)):
            continue
        value = json.loads(marker.read_text(encoding='utf-8'))
        if value.get('application') == 'NAVIKA':
            rel = marker.relative_to(root).parts
            # These are recovery artifacts of this root, not nested installations.
            if len(rel) == 3 and rel[0] == 'backups' and value.get('installation_id') == identity:
                continue
            raise StorageError('Persistent root contains another NAVIKA ownership marker')

def device_epoch():
    from platform_metadata import Repository
    repo = Repository()
    if not repo.exists():
        return 0
    with repo.connection() as db:
        row = db.execute("SELECT value FROM platform_values WHERE key='device_epoch'").fetchone()
    return int(row[0]) if row else 0

def bump_device_epoch(db):
    db.execute("INSERT INTO platform_values VALUES('device_epoch','1') ON CONFLICT(key) DO UPDATE SET value=CAST(CAST(value AS INTEGER)+1 AS TEXT)")

def uuid_text(value):
    try:
        result = str(uuid.UUID(str(value)))
    except (ValueError, TypeError, AttributeError):
        raise StorageError("A canonical ship/operation UUID is required")
    if result != str(value):
        raise StorageError("A canonical ship/operation UUID is required")
    return result

def child(root, name, writing=False):
    return checked(Path(root) / relative(name), root, writing=writing)

def ship_root(ship_id):
    return child(persistent_root() / "ships", uuid_text(ship_id))

def state():
    from platform_metadata import Repository
    return Repository().state()

def capture_startup_binding():
    global _process_generation
    with _process_lock:
        _process_generation = state()["generation"]
    return _process_generation

def generation():
    global _process_generation
    if _process_generation is None:
        with _process_lock:
            if _process_generation is None:
                _process_generation = state()["generation"]
    return _process_generation

def assert_epoch():
    current = state()
    expected = _epoch.get()
    if not _internal.get() and (current["generation"] != generation() or (expected is not None and expected != current["generation"])):
        raise StorageError("Storage binding changed; restart NAVIKA before operational use")
    return current

def operational():
    current = state()
    return current["mode"] == "legacy" or bool(current["active_ship_id"])

def resolve(key, writing=False):
    scope, target, legacy = SPECS[key]
    current = state()
    candidate = _candidate.get()
    if key == 'company_conversations':
        return child(persistent_root() / 'company', target, writing)
    if key == 'devices' and current['mode'] == 'legacy' and device_epoch() > 0:
        return child(persistent_root() / 'company', 'runtime/legacy_device_credentials.json', writing)
    if scope == "ship" and candidate:
        return child(ship_root(candidate), target, writing)
    if current["mode"] == "legacy":
        return legacy_root() / legacy
    if scope == "company":
        path = child(persistent_root() / "company", target, writing)
        return path
    assert_epoch()
    if not current["active_ship_id"]:
        if writing:
            raise StorageError("Register a local ship before writing operational data")
        return child(persistent_root() / "staging" / "unbound", target)
    if writing and current["maintenance"] and not (_internal.get() or _lease.get()):
        raise StorageError("NAVIKA is in maintenance mode")
    return child(ship_root(current["active_ship_id"]), target, writing)

@contextmanager
def internal(candidate=None):
    token = _internal.set(True)
    candidate_token = _candidate.set(candidate)
    try:
        yield
    finally:
        _candidate.reset(candidate_token)
        _internal.reset(token)

class ScopedPath(os.PathLike):
    """Path-compatible late binding; do not snapshot a ship path at import time."""
    def __init__(self, key, extra=(), parents=0):
        self.key, self.extra, self.parent_count = key, tuple(extra), parents
    def path(self, writing=False):
        base = resolve(self.key, writing=writing)
        result = base
        for step in self.extra:
            result = result.parent if step == '..' else result / step
        for _ in range(self.parent_count):
            result = result.parent
        current = state()
        if current["mode"] != "legacy":
            scope = SPECS[self.key][0]
            boundary = persistent_root() / 'company' if scope == 'company' else ship_root(_candidate.get() or current['active_ship_id']) if (_candidate.get() or current['active_ship_id']) else persistent_root() / 'staging' / 'unbound'
            checked(result, boundary, writing=writing)
        return result
    def __fspath__(self): return str(self.path())
    def __str__(self): return str(self.path())
    def __repr__(self): return "ScopedPath(" + repr(self.key) + ")"
    def __truediv__(self, value):
        return ScopedPath(self.key, self.extra + ('..',) * self.parent_count + relative(value).parts)
    @property
    def parent(self): return ScopedPath(self.key, self.extra + ('..',) * self.parent_count + ('..',))
    def __getattr__(self, name): return getattr(self.path(), name)
    def open(self, mode="r", *args, **kwargs): return self.path(any(c in mode for c in "wax+")).open(mode, *args, **kwargs)
    def mkdir(self, *args, **kwargs): return self.path(True).mkdir(*args, **kwargs)
    def write_text(self, *args, **kwargs): return self.path(True).write_text(*args, **kwargs)
    def write_bytes(self, *args, **kwargs): return self.path(True).write_bytes(*args, **kwargs)
    def unlink(self, *args, **kwargs): return self.path(True).unlink(*args, **kwargs)
    def replace(self, target): return self.path(True).replace(target)
    def rename(self, target): return self.path(True).rename(target)
    def touch(self, *args, **kwargs): return self.path(True).touch(*args, **kwargs)
    def resolve(self, *args, **kwargs): return self.path().resolve(*args, **kwargs)

def path(key):
    if key not in SPECS:
        raise KeyError(key)
    return ScopedPath(key)

def identity(username, role):
    from platform_metadata import Repository
    current = state()
    if role == "superadmin" or current["mode"] == "legacy":
        account = Repository().account(username) if role == 'superadmin' and current['mode'] == 'managed' else None
        return {"ship_id": None, "account_id": account['account_id'] if account else None, "membership_revision": None, "storage_generation": current["generation"]}
    if not current["active_ship_id"]:
        raise StorageError("No local ship is registered")
    member = Repository().membership(username, current["active_ship_id"])
    if not member:
        raise StorageError("This account has no membership in the local ship")
    return {"ship_id": current["active_ship_id"], "account_id": member["account_id"],
            "membership_revision": member["revision"], "storage_generation": current["generation"]}

def validate_session(session):
    if session.get("role") == "superadmin":
        return True
    current = state()
    if current["mode"] == "legacy":
        return session.get("ship_id") is None
    try:
        wanted = identity(session["username"], session.get("role"))
    except StorageError:
        return False
    return all(session.get(key) == value for key, value in wanted.items())

def processed_asset(name):
    local = path("image_base") / "Processed_Dataset" / name
    return local.path() if local.is_file() else (path("dataset") / name).path()

def maintenance_audit():
    return child(persistent_root() / 'company', 'audit/maintenance.jsonl', writing=True)

def guard_write(value):
    """Used at durable-write boundaries, including callers that snapshot a Path."""
    target = Path(value).absolute()
    root = persistent_root()
    if target.is_relative_to(root):
        checked(target, root, writing=True)
        if target.is_relative_to(root / 'defaults' / 'published') and not _internal.get():
            raise StorageError('Published defaults are immutable to ordinary writes')
        if target.is_relative_to(root / 'ships') and not _internal.get():
            current = assert_epoch()
            if not current['active_ship_id'] or not target.is_relative_to(ship_root(current['active_ship_id'])):
                raise StorageError('Write belongs to another ship')
            if current['maintenance'] and not _lease.get():
                raise StorageError('NAVIKA is in maintenance mode')
    return target

