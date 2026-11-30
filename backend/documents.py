"""
Reference documents for the "Available Documents" hub screen: an admin
uploads manuals/videos/presentations/photos, and everyone can see and
download them. Read access is open, matching /ask; uploads and deletes
require an admin session -- rag_server.py's require_admin_session
dependency verifies the caller once at the API boundary (see sessions.py)
and passes down the already-verified username.
"""

import json
import shutil
import tempfile
import threading
import time
import uuid
import os
from file_safety import atomic_json, contained_file, validate_existing, copy_upload
import storage_resolver as storage
from storage_resolver import path as storage_path
from pathlib import Path

import settings_store

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DOCUMENTS_FILE = storage_path('documents')
UPLOAD_DIR = storage_path('document_files')


def default_documents_root():
    """Company-owned revision area, outside ship reset targets."""
    return storage.child(storage.persistent_root() / 'company', 'revisions/documents')


def default_documents_index_path():
    return storage.child(default_documents_root(), 'index.json')


def default_documents_files_root():
    return storage.child(default_documents_root(), 'files')


def default_document_signature():
    """Bounded marker used by the combined-library read model."""
    path = default_documents_index_path()
    try:
        stat = path.stat()
        return (str(path), stat.st_mtime_ns, stat.st_size)
    except FileNotFoundError:
        return (str(path), None)


def list_default_documents():
    """Return immutable Platform documents stored in company revisions."""
    index = default_documents_index_path()
    if not index.is_file():
        return []
    data = json.loads(index.read_text(encoding='utf-8'))
    if data.get('schema_version') != 1 or not isinstance(data.get('files'), list):
        raise ValueError('Unsupported shared-default document index; preserve it for recovery')
    files_root = default_documents_files_root()
    result = []
    for row in data['files']:
        filename = str(row.get('filename') or '')
        if not filename or Path(filename).name != filename:
            raise ValueError('Invalid shared-default document filename')
        metadata = row.get('metadata')
        if not isinstance(metadata, dict):
            raise ValueError('Invalid shared-default document metadata')
        path = contained_file(files_root, filename)
        missing = not path.is_file()
        item = dict(metadata)
        item.update({
            'id': 'default:' + str(row.get('source_id', filename)),
            'url': '/static/default-documents/' + filename,
            'fixed': True,
            'missing': missing,
            'size_bytes': path.stat().st_size if not missing else None,
            '_provenance': {'source': 'default'},
            'provenance': {'source': 'default'},
        })
        result.append(item)
    return result


def _allowed_extensions():
    """Superadmin-configurable (settings_store key "document_allowed_extensions");
    read fresh on every upload so a change applies immediately."""
    raw = settings_store.get("document_allowed_extensions") or ""
    return {ext.strip().lower() for ext in raw.split(",") if ext.strip()}

# rag_server's routes are plain `def`s, so FastAPI runs concurrent requests
# (e.g. an admin's delete overlapping a technician's Quest-recording upload)
# in different worker threads. Every function below that reads-modifies-
# writes DOCUMENTS_FILE holds this for the whole cycle, otherwise two
# overlapping requests could each load the same on-disk snapshot before
# either saves, and whichever saves last would silently undo the other's
# change (see the identical fix and its write-up in logbook.py).
_LOCK = threading.Lock()


def _load():
    if not DOCUMENTS_FILE.exists():
        return {"files": [], "next_id": 1}
    with open(DOCUMENTS_FILE, "r", encoding="utf-8") as f:
        return json.load(f)


def _save(data):
    validate_existing(DOCUMENTS_FILE, {"files": list})
    atomic_json(DOCUMENTS_FILE, data)


UPLOADED_URL_PREFIX = "/static/uploaded_documents/"
MAX_NAME_LENGTH = 200


def _stored_path(entry):
    return contained_file(UPLOAD_DIR, Path(entry["url"]).name)


def list_documents():
    """Every entry plus its real size on disk. ``missing`` marks a file whose
    entry exists but whose stored file is gone, so the page can say so instead
    of offering a broken link. Entries stored elsewhere get no size."""
    defaults = list_default_documents()
    data = _load()
    promoted_ids = set()
    if storage.state()['mode'] == 'legacy' and defaults:
        index = json.loads(default_documents_index_path().read_text(encoding='utf-8'))
        promoted_ids = {str(row.get('source_id')) for row in index['files']}
    files = []
    for entry in data["files"]:
        if str(entry.get('id')) in promoted_ids:
            continue
        item = dict(entry)
        if str(entry.get("url") or "").startswith(UPLOADED_URL_PREFIX):
            path = _stored_path(entry)
            item["missing"] = not path.is_file()
            item["size_bytes"] = path.stat().st_size if not item["missing"] else None
        files.append(item)
    return defaults + sorted(files, key=lambda d: d["uploaded_at"], reverse=True)


def allowed_extensions():
    """The upload types allowed right now (for the upload dialog)."""
    return sorted(_allowed_extensions())


def rename_document(admin_username, doc_id, new_name):
    """Change a document's display name (the stored file is not touched).
    admin_username is already a verified identity with documents.manage."""
    name = " ".join(str(new_name or "").split())
    if not name:
        return False, "Enter a title"
    if len(name) > MAX_NAME_LENGTH:
        return False, f"Keep the title under {MAX_NAME_LENGTH} characters"
    with _LOCK:
        data = _load()
        target = next((d for d in data["files"] if d["id"] == doc_id), None)
        if not target:
            return False, "Document not found"
        target["name"] = name
        target["renamed_by"] = str(admin_username or "").strip()
        target["renamed_at"] = time.strftime("%Y-%m-%d %H:%M")
        _save(data)
        return True, f"Title saved: {name}"


def _register(suffix, write_file, display_name, fallback_name, tags=None, subsystem=None, source=None, uploaded_by=None):
    """Allocates the next id, lets write_file(dest_path) put the content in place, and records
    the entry -- all under _LOCK. Stored files always live in UPLOAD_DIR, which is where
    delete_document() looks for them."""
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    with _LOCK:
        data = _load()
        doc_id = data.get("next_id", 1)
        data["next_id"] = doc_id + 1

        stored_filename = f"{doc_id}_{uuid.uuid4().hex}{suffix}"
        stored_path = contained_file(UPLOAD_DIR, stored_filename)
        try:
            write_file(stored_path)
        except Exception:
            stored_path.unlink(missing_ok=True)
            raise

        entry = {
            "id": doc_id,
            "name": (display_name or fallback_name or "Untitled").strip(),
            "url": f"/static/uploaded_documents/{stored_filename}",
            "type": suffix.lstrip("."),
            "uploaded_at": time.strftime("%Y-%m-%d %H:%M"),
            "tags": [tag.strip() for tag in str(tags or "").split(",") if tag.strip()],
            "subsystem": str(subsystem or "").strip(),
            "source": str(source or "").strip(),
            "uploaded_by": str(uploaded_by or "").strip(),
        }
        data["files"].append(entry)
        try:
            _save(data)
        except Exception:
            stored_path.unlink(missing_ok=True)
            raise
        return True, f"Uploaded {entry['name']}", entry


def _store_document(display_name, filename, file_bytes, tags=None, subsystem=None, source=None, uploaded_by=None):
    suffix = Path(filename or "").suffix.lower()
    if suffix not in _allowed_extensions():
        return False, f"Unsupported file type: {suffix or 'unknown'}", None

    def write_file(destination):
        with open(destination, "wb") as f:
            f.write(file_bytes)

    return _register(suffix, write_file, display_name, filename, tags=tags, subsystem=subsystem,
                     source=source, uploaded_by=uploaded_by)


def add_document(admin_username, display_name, filename, file_bytes, tags=None, subsystem=None, source=None):
    """Admin upload for normal documents and reference media.
    admin_username is already a verified admin identity."""
    return _store_document(
        display_name, filename, file_bytes, tags=tags, subsystem=subsystem,
        source=source, uploaded_by=admin_username,
    )


def add_document_stream(username, display_name, filename, stream, tags=None, subsystem=None, source=None):
    suffix = Path(filename or "").suffix.lower()
    if suffix not in _allowed_extensions():
        return False, "Unsupported file type", None
    return _register(suffix, lambda target: copy_upload(stream, target), display_name, filename,
                     tags=tags, subsystem=subsystem, source=source, uploaded_by=username)


def add_quest_screenshot_file(username, display_name, source_path, tags=None, source=None):
    """Copy a NAVIKA Cast screenshot (PNG decoded from the cast stream) into the library."""
    source_path = Path(source_path)
    if source_path.suffix.lower() != ".png" or not source_path.is_file():
        return False, "Quest screenshot file not found", None
    return _register(".png", lambda destination: shutil.copyfile(source_path, destination), display_name,
                     "Quest screenshot", tags=tags, source=source or "Quest live cast screenshot",
                     uploaded_by=username)


def delete_document(admin_username, doc_id):
    """admin_username is already a verified admin identity."""
    with _LOCK:
        data = _load()
        target = next((d for d in data["files"] if d["id"] == doc_id), None)
        if not target:
            return False, "Document not found"

        # Derived from UPLOAD_DIR + the stored filename (the URL's basename)
        # rather than reconstructed from the URL prefix -- robust to the public
        # URL path and the on-disk folder name ever diverging.
        stored_path = _stored_path(target)
        # Metadata commits first: failure never destroys the registered file.
        data["files"] = [d for d in data["files"] if d["id"] != doc_id]
        _save(data)
        try:
            stored_path.unlink(missing_ok=True)
        except OSError:
            # Retain bytes for recovery. Guarded serving checks the active registry,
            # so a removed document cannot be fetched through its former URL.
            import audit_log
            audit_log.append(admin_username, "document.cleanup_pending", str(doc_id))
        return True, f"Removed {target['name']}"
