"""Verified snapshots and recoverable quarantine; no recursive delete operations."""
import json
import os
import shutil
import sqlite3
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from platform_metadata import Repository, now
import storage_resolver as storage
import storage_runtime
import content_registry as content
from file_safety import atomic_json, restrict_file

def operation(kind, ship_id, payload, request_key=None):
    repo = Repository()
    repo.initialize()
    identifier = str(uuid.uuid4())
    if kind == 'reset':
        history = storage.resolve('company_conversations')
        payload['company_history'] = {'sha256': content.sha(history), 'size': history.stat().st_size} if history.is_file() else None
    with repo.transaction() as db:
        db.execute("INSERT INTO operations(operation_id,kind,request_key,ship_id,state,step,started_at,updated_at,payload) VALUES(?,?,?,?,'running','created',?,?,?)",
                   (identifier, kind, request_key or identifier, ship_id, now(), now(), json.dumps(payload)))
    return repo.operation(identifier)


def _company_history_path(op):
    return storage.child(storage.persistent_root() / 'quarantine', op['operation_id'] + '/company_history/records.json', writing=True)


def _quarantine_company_history(op):
    """Clear active Platform chat too; preserve verified bytes for recovery."""
    if 'company_history' not in op['payload']:
        return  # Older operation journals keep their original semantics.
    expected = op['payload']['company_history']
    source = storage.resolve('company_conversations', writing=True)
    destination = _company_history_path(op)
    if expected is None:
        if source.exists():
            raise ValueError('Platform conversations changed after reset preview')
        return
    present = source if source.exists() else destination
    if not present.is_file() or present.stat().st_size != expected['size'] or content.sha(present) != expected['sha256']:
        raise ValueError('Platform conversations changed after reset preview')
    if source.exists():
        backup_directory(source.parent, op['operation_id'], 'company_history')
        destination.parent.mkdir(parents=True, exist_ok=True)
        restrict_file(destination.parent)
        if destination.exists():
            raise ValueError('Platform conversation quarantine already exists')
        os.replace(source, destination)


def _restore_company_history(op):
    if not op['payload'].get('company_history'):
        return
    source = _company_history_path(op)
    destination = storage.resolve('company_conversations', writing=True)
    if source.exists():
        expected = op['payload']['company_history']
        if content.sha(source) != expected['sha256'] or source.stat().st_size != expected['size']:
            raise ValueError('Platform conversation quarantine changed')
        if destination.exists():
            raise ValueError('Platform conversation recovery destination exists')
        destination.parent.mkdir(parents=True, exist_ok=True)
        os.replace(source, destination)


def _verify_company_history(op):
    if 'company_history' not in op['payload']:
        return
    if storage.resolve('company_conversations').exists():
        raise ValueError('Reset left active Platform conversations')
    expected = op['payload']['company_history']
    if expected:
        path = _company_history_path(op)
        if not path.is_file() or path.stat().st_size != expected['size'] or content.sha(path) != expected['sha256']:
            raise ValueError('Platform conversation quarantine changed')

def backup_directory(source, operation_id, label="ship"):
    destination = storage.child(storage.persistent_root() / "backups", operation_id + "/" + label)
    if destination.exists() and (destination / "manifest.json").exists():
        info = json.loads((destination / "manifest.json").read_text(encoding='utf-8'))
        if info['files'] != content.tree_manifest(source):
            raise ValueError('Existing recovery backup belongs to a different snapshot')
        content.verify_tree(destination / "files", info["files"])
        return destination
    destination.mkdir(parents=True, exist_ok=True)
    restrict_file(destination)
    before = content.tree_manifest(source)
    for row in before:
        content.safe_copy(storage.child(source, row["path"]), storage.child(destination / "files", row["path"]))
    content.verify_tree(source, before)
    content.verify_tree(destination / "files", before)
    atomic_json(destination / "manifest.json", {"source": str(source), "files": before, "directories": content.directory_manifest(source), "created_at": now()}, private=True)
    return destination

def backup_metadata(operation_id):
    repo = Repository()
    target = storage.child(storage.persistent_root() / "backups", operation_id + "/platform.sqlite3")
    target.parent.mkdir(parents=True, exist_ok=True)
    restrict_file(target.parent)
    content.safe_copy(storage.persistent_root() / 'storage_root.json', target.parent / 'storage_root.json')
    if target.exists():
        with sqlite3.connect(target) as existing:
            if existing.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
                raise ValueError('Existing metadata backup is corrupt')
            row = existing.execute('SELECT installation_id FROM installation WHERE singleton=1').fetchone()
            operation = existing.execute('SELECT operation_id FROM operations WHERE operation_id=?', (operation_id,)).fetchone()
            if not row or row[0] != repo.state()['installation_id'] or not operation:
                raise ValueError('Existing metadata backup belongs to another operation/installation')
        return target
    with repo.connection() as source:
        with sqlite3.connect(target) as destination:
            source.backup(destination)
            if destination.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                raise ValueError("Metadata backup verification failed")
    restrict_file(target)
    return target

def verify_company(password, username, developer_local=False):
    """Fresh authentication using the provisioned Platform Admin credential."""
    import auth
    result = auth.verify_login(username, password, "admin", developer_local=developer_local)
    if not result.success or result.role != "superadmin":
        raise ValueError("Fresh Platform Admin authentication is required")
    return content.sha(storage.resolve("company_credential"))

PENDING = ("running", "awaiting_restart", "recovery_required", "preview", "rolling_back")

@storage_runtime.serialized
def reset_preview(username, password, developer_local=False):
    repo = Repository()
    repo.initialize()
    fingerprint = verify_company(password, username, developer_local)
    current = repo.state()
    if any(op["state"] in PENDING for op in repo.operations()):
        raise ValueError("Resolve the pending lifecycle operation first")
    if current["mode"] == "legacy" and not current["active_ship_id"]:
        return _legacy_preview(repo, current, username, fingerprint)
    if current["mode"] != "managed" or not current["active_ship_id"]:
        raise ValueError("There is no active local ship to reset")
    with storage_runtime.quiesce():
        ship_id = current["active_ship_id"]
        root = storage.ship_root(ship_id)
        import ship_registry
        ship_registry.validate_ship(ship_id)
        content.verify_defaults()
        manifest = content.tree_manifest(root)
        imported={'packages':0,'bytes':0}
        with repo.connection() as db:
            if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='import_packages'").fetchone():
                row=db.execute("SELECT COUNT(*),COALESCE(SUM(total_bytes),0) FROM import_packages WHERE local_ship_id=? AND status!='quarantined'",(ship_id,)).fetchone()
                imported={'packages':row[0],'bytes':row[1]}
        payload = {"installation_generation": current["generation"], "manifest": manifest,
                   'imports':imported,
                   "company_sha256": fingerprint, "actor": username,
                   "expires_at": (datetime.now(timezone.utc) + timedelta(minutes=10)).isoformat(),
                   "before_metadata": repo.logical_snapshot(), "directories": content.directory_manifest(root),
                   "targets": [str(root)], "preserved": ["company administrator/configuration", "published defaults",
                     "company revisions", "backups", "operation/audit history", "application/model assets"],
                   "confirmation": "RESET " + ship_id,
                   "file_count": len(manifest), "bytes": sum(row["size"] for row in manifest)}
        op = operation("reset", ship_id, payload)
        repo.update_operation(op["operation_id"], state="preview", step="confirmation_required")
        return repo.operation(op["operation_id"])

@storage_runtime.serialized
def cancel_preview(operation_id):
    repo = Repository()
    op = repo.operation(operation_id)
    if op["state"] != "preview":
        raise ValueError("Only an unexecuted preview can be cancelled")
    repo.update_operation(operation_id, state="cancelled", step="cancelled")
    storage_runtime.resume()
    return repo.operation(operation_id)

@storage_runtime.serialized
def execute_reset(operation_id, username, password, confirmation, developer_local=False):
    repo = Repository()
    op = repo.operation(operation_id)
    if op["kind"] != "reset":
        raise ValueError("Not a reset operation")
    if op["state"] in ("awaiting_restart", "complete"):
        return op
    if op['state'] not in ('preview','running','recovery_required'):
        raise ValueError('This reset preview is no longer executable')
    payload = op["payload"]
    if confirmation != payload["confirmation"]:
        raise ValueError("Typed reset confirmation does not match this ship")
    fingerprint = verify_company(password, username, developer_local)
    if username != payload["actor"] or fingerprint != payload["company_sha256"]:
        raise ValueError("Reset authentication does not match the preview")
    if op["state"] == "preview" and datetime.now(timezone.utc) > datetime.fromisoformat(payload["expires_at"]):
        raise ValueError("Reset preview expired; cancel it and generate a new preview")
    current = repo.state()
    if payload.get('scope') == 'legacy':
        return _execute_legacy_clear(repo, op, current, fingerprint)
    committed = current['active_ship_id'] is None and current['mode'] == 'managed' and current['generation'] == payload['installation_generation'] + 1
    if not committed and (current["active_ship_id"] != op["ship_id"] or current["generation"] != payload["installation_generation"]):
        raise ValueError("Storage changed after the reset preview")
    root = storage.ship_root(op["ship_id"])
    quarantine = storage.child(storage.persistent_root() / "quarantine", operation_id + "/ship")
    try:
        with storage_runtime.quiesce():
            content.verify_defaults()
            if committed:
                content.verify_tree(quarantine, payload['manifest'])
                repo.update_operation(operation_id, state='awaiting_restart', step='quarantined', recovery_status='restart_verification')
                return repo.operation(operation_id)
            if root.exists():
                content.verify_tree(root, payload["manifest"])
            elif not quarantine.exists():
                raise ValueError("Neither source nor recoverable quarantine is present")
            repo.update_operation(operation_id, state="running", step="backup")
            if root.exists():
                backup_directory(root, operation_id)
            else:
                backup_directory(quarantine, operation_id)
            backup_metadata(operation_id)
            _quarantine_company_history(op)
            repo.update_operation(operation_id, step="quarantine")
            quarantine.parent.mkdir(parents=True, exist_ok=True)
            restrict_file(quarantine.parent)
            if root.exists():
                if quarantine.exists():
                    raise ValueError("Quarantine destination already exists; recovery inspection is required")
                storage.checked(root, storage.persistent_root(), writing=True)
                os.replace(root, quarantine)
            content.verify_tree(quarantine, payload["manifest"])
            with repo.transaction() as db:
                db.execute("UPDATE accounts SET retired=1 WHERE kind!='company'")
                db.execute("DELETE FROM memberships WHERE ship_id=?", (op["ship_id"],))
                db.execute("UPDATE ships SET status='reset' WHERE ship_id=?", (op["ship_id"],))
                if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='import_packages'").fetchone():
                    db.execute("UPDATE import_packages SET status='quarantined' WHERE local_ship_id=?",(op['ship_id'],))
                    db.execute("UPDATE operations SET state='quarantined',step='deployment_reset' WHERE kind='import_publication' AND ship_id=? AND state!='complete'",(op['ship_id'],))
                db.execute("UPDATE installation SET active_ship_id=NULL,generation=generation+1,maintenance=1,mode='managed' WHERE singleton=1")
                db.execute("UPDATE operations SET state='awaiting_restart',step='quarantined',recovery_status='restart_verification',updated_at=? WHERE operation_id=?", (now(), operation_id))
            # No domain/business reconciliation is executed during reset.
            content.verify_defaults()
            if content.sha(storage.resolve("company_credential")) != fingerprint:
                raise ValueError("Company credential did not survive reset")
            return repo.operation(operation_id)
    except Exception as exc:
        import ship_registry
        repo.update_operation(operation_id, state="recovery_required", error=ship_registry.safe_error(exc), recovery_status="retry_or_rollback")
        raise


# ---- Legacy deployment clear ------------------------------------------------------------
# An unregistered legacy installation keeps its ship-owned stores in the application
# layout. Clearing it is the reset above (preview, fresh Company authentication, typed
# confirmation, verified backup, quarantine by move, journal, restart verification)
# applied to those locations. Company reference content stays where it is.
LEGACY_CONFIRMATION = "RESET NAVIKA"
# Ship-scoped keys whose legacy location also holds Company content.
LEGACY_KEPT = ("image_base", "tts_cache")  # the whole data/ folder; audio referenced by the Company manifest
LEGACY_PRESERVED = ["company administrator/configuration", "company reference content and pictures", "published defaults",
                    "company revisions", "company conversations", "backups", "operation/audit history",
                    "application/model assets and audio cache"]

def legacy_targets():
    root = storage.legacy_root()
    return sorted(legacy for key, (scope, _, legacy) in storage.SPECS.items()
                  if scope == "ship" and key not in LEGACY_KEPT and storage.child(root, legacy).exists())

def legacy_manifest(base, targets):
    """Files under the cleared locations, keyed by their legacy relative path."""
    rows = []
    for name in targets:
        path = storage.child(base, name)
        if path.is_dir():
            rows += [{**row, "path": name + "/" + row["path"]} for row in content.tree_manifest(path)]
        elif path.is_file():
            rows.append({"path": name, "size": path.stat().st_size, "sha256": content.sha(path)})
    return sorted(rows, key=lambda row: row["path"])

def _same_files(base, targets, manifest):
    if legacy_manifest(base, targets) != manifest:
        raise ValueError("Stored files do not match their verified inventory")

def _abandoned(repo):
    """A started preparation (incomplete registration/rehearsal) is abandoned by the clear."""
    with repo.connection() as db:
        ships = [row[0] for row in db.execute("SELECT ship_id FROM ships WHERE status NOT IN ('reset','rolled_back')")]
    operations = {op["operation_id"]: {"state": op["state"], "step": op["step"]} for op in repo.operations()
                  if op["ship_id"] in ships and op["kind"] in ("registration", "migration") and op["state"] not in ("complete", "cancelled", "rolled_back")}
    roots = {ship: content.tree_manifest(storage.ship_root(ship)) for ship in ships if storage.ship_root(ship).exists()}
    return ships, operations, roots

def _legacy_preview(repo, current, username, fingerprint):
    import ship_registry
    root = storage.legacy_root()
    if os.stat(root).st_dev != os.stat(storage.persistent_root()).st_dev:
        raise ValueError("The application folder and the persistent data folder must be on the same drive to clear NAVIKA safely")
    with storage_runtime.quiesce():
        content.verify_defaults()
        targets = legacy_targets()
        ships, operations, roots = _abandoned(repo)
        if not ship_registry.legacy_has_operational_data() and not ships:
            raise ValueError("There is no ship or deployment data to clear")
        manifest = legacy_manifest(root, targets)
        payload = {"scope": "legacy", "installation_generation": current["generation"], "manifest": manifest,
                   "legacy_targets": targets, "abandoned_ships": ships, "abandoned_operations": operations, "ship_manifests": roots,
                   "imports": {"packages": 0, "bytes": 0}, "company_sha256": fingerprint, "actor": username,
                   "expires_at": (datetime.now(timezone.utc) + timedelta(minutes=10)).isoformat(),
                   "before_metadata": repo.logical_snapshot(), "targets": [str(root / name) for name in targets],
                   "preserved": LEGACY_PRESERVED, "confirmation": LEGACY_CONFIRMATION,
                   "file_count": len(manifest), "bytes": sum(row["size"] for row in manifest)}
        op = operation("reset", None, payload)
        repo.update_operation(op["operation_id"], state="preview", step="confirmation_required")
        return repo.operation(op["operation_id"])

def _legacy_backup(op):
    payload, operation_id = op["payload"], op["operation_id"]
    folder = storage.child(storage.persistent_root() / "backups", operation_id + "/legacy")
    quarantine = storage.child(storage.persistent_root() / "quarantine", operation_id + "/legacy")
    if (folder / "manifest.json").exists():
        info = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
        if info["files"] != payload["manifest"]:
            raise ValueError("Existing recovery backup belongs to a different snapshot")
    else:
        folder.mkdir(parents=True, exist_ok=True)
        restrict_file(folder)
        for row in payload["manifest"]:
            # A retry after a partial move copies from the quarantine half.
            source = storage.child(storage.legacy_root(), row["path"])
            if not source.exists():
                source = storage.child(quarantine, row["path"])
            content.safe_copy(source, storage.child(folder / "files", row["path"]))
        atomic_json(folder / "manifest.json", {"files": payload["manifest"], "targets": payload["legacy_targets"], "created_at": now()}, private=True)
    _same_files(folder / "files", payload["legacy_targets"], payload["manifest"])
    for ship in payload["ship_manifests"]:
        source = storage.ship_root(ship)
        backup_directory(source if source.exists() else storage.child(storage.persistent_root() / "quarantine", operation_id + "/ships/" + ship), operation_id, "ships/" + ship)
    backup_metadata(operation_id)

def _company_conversations(repo, quarantine):
    """The approved migration rule: Platform Admin history moves to Company storage."""
    with repo.connection() as db:
        if db.execute("SELECT 1 FROM platform_values WHERE key='company_history_ready'").fetchone():
            return
    import auth
    username = auth.platform_username()
    source = storage.legacy_root() / storage.SPECS["conversations"][2]
    if not source.exists():
        source = storage.child(quarantine, storage.SPECS["conversations"][2])  # retry after a partial move
    records = content.validate_json(source, "conversations") if source.exists() else {"conversations": []}
    company = {**records, "conversations": [item for item in records["conversations"] if item.get("user_id") == username]}
    target = storage.resolve("company_conversations")
    if target.exists() and json.loads(target.read_text(encoding="utf-8")) != company:
        raise ValueError("Company conversation destination contains unknown data")
    atomic_json(target, company, private=True)

def _execute_legacy_clear(repo, op, current, fingerprint):
    payload, operation_id = op["payload"], op["operation_id"]
    targets = payload["legacy_targets"]
    legacy = storage.legacy_root()
    quarantine = storage.child(storage.persistent_root() / "quarantine", operation_id + "/legacy")
    if current["mode"] == "legacy" and current["generation"] == payload["installation_generation"] + 1:
        _same_files(quarantine, targets, payload["manifest"])
        repo.update_operation(operation_id, state="awaiting_restart", step="quarantined", recovery_status="restart_verification")
        return repo.operation(operation_id)
    if current["mode"] != "legacy" or current["active_ship_id"] or current["generation"] != payload["installation_generation"]:
        raise ValueError("Storage changed after the reset preview")
    try:
        with storage_runtime.quiesce():
            content.verify_defaults()
            # Every file is in exactly one place: still in use, or already quarantined.
            for row in payload["manifest"]:
                here, moved = storage.child(legacy, row["path"]), storage.child(quarantine, row["path"])
                found = here if here.exists() else moved
                if not found.is_file() or found.stat().st_size != row["size"] or content.sha(found) != row["sha256"]:
                    raise ValueError("Original installation changed since the reset preview")
            if set(legacy_targets()) - set(targets):
                raise ValueError("Files were added/removed after the approved inventory")
            repo.update_operation(operation_id, state="running", step="backup")
            _legacy_backup(op)
            if 'company_history' in payload:
                _quarantine_company_history(op)
            else:
                _company_conversations(repo, quarantine)
            repo.update_operation(operation_id, step="quarantine")
            quarantine.mkdir(parents=True, exist_ok=True)
            restrict_file(quarantine.parent)
            for name in targets:
                source, destination = storage.child(legacy, name), storage.child(quarantine, name)
                if source.exists():
                    if destination.exists():
                        raise ValueError("Quarantine destination already exists; recovery inspection is required")
                    storage.checked(source, legacy, writing=True)
                    destination.parent.mkdir(parents=True, exist_ok=True)
                    os.replace(source, destination)
                checkpoint("legacy_clear_moved")
            _same_files(quarantine, targets, payload["manifest"])
            for ship, manifest in payload["ship_manifests"].items():
                source = storage.ship_root(ship)
                destination = storage.child(storage.persistent_root() / "quarantine", operation_id + "/ships/" + ship)
                if source.exists():
                    if destination.exists():
                        raise ValueError("Quarantine destination already exists; recovery inspection is required")
                    destination.parent.mkdir(parents=True, exist_ok=True)
                    os.replace(source, destination)
                content.verify_tree(destination, manifest)
            from storage_resolver import bump_device_epoch
            with repo.transaction() as db:
                db.execute("UPDATE accounts SET retired=1 WHERE kind!='company'")
                for ship in payload["abandoned_ships"]:
                    db.execute("DELETE FROM memberships WHERE ship_id=?", (ship,))
                    db.execute("UPDATE ships SET status='reset' WHERE ship_id=?", (ship,))
                for abandoned in payload["abandoned_operations"]:
                    db.execute("UPDATE operations SET state='cancelled',step='deployment_reset',updated_at=? WHERE operation_id=?", (now(), abandoned))
                db.execute("INSERT INTO platform_values VALUES('company_history_ready','true') ON CONFLICT(key) DO NOTHING")
                bump_device_epoch(db)  # paired headsets of the removed accounts stop authenticating
                db.execute("UPDATE installation SET generation=generation+1,maintenance=1 WHERE singleton=1")
                db.execute("UPDATE operations SET state='awaiting_restart',step='quarantined',recovery_status='restart_verification',updated_at=? WHERE operation_id=?", (now(), operation_id))
            content.verify_defaults()
            if content.sha(storage.resolve("company_credential")) != fingerprint:
                raise ValueError("Company credential did not survive reset")
            return repo.operation(operation_id)
    except Exception as exc:
        import ship_registry
        repo.update_operation(operation_id, state="recovery_required", error=ship_registry.safe_error(exc), recovery_status="retry_or_rollback")
        raise

def _verify_legacy_backup(op):
    folder = storage.child(storage.persistent_root() / "backups", op["operation_id"] + "/legacy")
    if not (folder / "manifest.json").is_file():
        raise ValueError("Verified reset backup manifest is missing")
    info = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    if info["files"] != op["payload"]["manifest"]:
        raise ValueError("Reset backup does not match the journal")
    _same_files(folder / "files", op["payload"]["legacy_targets"], info["files"])
    for ship, manifest in op["payload"]["ship_manifests"].items():
        ship_backup = storage.child(storage.persistent_root() / "backups", op["operation_id"] + "/ships/" + ship)
        content.verify_tree(ship_backup / "files", manifest)
    _verify_metadata_backup(op)
    return folder / "files"

def _verify_legacy_clear(op):
    current = storage.state()
    if current["active_ship_id"] or current["mode"] != "legacy":
        raise ValueError("Reset verification found an active ship")
    payload = op["payload"]
    if any(storage.child(storage.legacy_root(), name).exists() for name in payload["legacy_targets"]):
        raise ValueError("Reset source unexpectedly exists")
    _same_files(storage.child(storage.persistent_root() / "quarantine", op["operation_id"] + "/legacy"), payload["legacy_targets"], payload["manifest"])
    for ship, manifest in payload["ship_manifests"].items():
        if storage.ship_root(ship).exists():
            raise ValueError("Reset source ship directory unexpectedly exists")
        content.verify_tree(storage.child(storage.persistent_root() / "quarantine", op["operation_id"] + "/ships/" + ship), manifest)
    _verify_legacy_backup(op)

def _restore_legacy(op):
    """Move the quarantined legacy stores (and abandoned preparation folders) back."""
    payload, operation_id = op["payload"], op["operation_id"]
    _verify_legacy_backup(op)
    quarantine = storage.child(storage.persistent_root() / "quarantine", operation_id + "/legacy")
    for name in payload["legacy_targets"]:
        source, destination = storage.child(quarantine, name), storage.child(storage.legacy_root(), name)
        if source.exists():
            if destination.exists():
                raise ValueError("Recovery source and destination both exist")
            destination.parent.mkdir(parents=True, exist_ok=True)
            os.replace(source, destination)
            checkpoint("rollback_source_moved")
        elif not destination.exists():
            raise ValueError("Quarantined data is missing; restore it from the verified backup with recovery inspection")
    _same_files(storage.legacy_root(), payload["legacy_targets"], payload["manifest"])
    for ship, manifest in payload["ship_manifests"].items():
        source = storage.child(storage.persistent_root() / "quarantine", operation_id + "/ships/" + ship)
        if source.exists():
            if storage.ship_root(ship).exists():
                raise ValueError("Recovery source and destination both exist")
            os.replace(source, storage.ship_root(ship))
        content.verify_tree(storage.ship_root(ship), manifest)


def checkpoint(stage):
    """Named interruption boundary; production deliberately does nothing."""
    return None


def verify_partial(root, expected):
    expected_by_path = {row['path']: row for row in expected}
    for row in content.tree_manifest(root):
        if expected_by_path.get(row['path']) != row:
            raise ValueError('Recovery target contains unknown or modified bytes')


def verify_backup(op):
    folder = storage.child(storage.persistent_root() / 'backups', op['operation_id'] + '/ship')
    manifest_file = folder / 'manifest.json'
    if not manifest_file.is_file():
        raise ValueError('Verified reset backup manifest is missing')
    info = json.loads(manifest_file.read_text(encoding='utf-8'))
    if info['files'] != op['payload']['manifest']:
        raise ValueError('Reset backup does not match the journal')
    if op['payload'].get('directories') is not None and info.get('directories') != op['payload']['directories']:
        raise ValueError('Reset directory manifest does not match its backup')
    content.verify_tree(folder / 'files', info['files'])
    _verify_metadata_backup(op)
    return folder / 'files'


def _verify_metadata_backup(op):
    database = storage.child(storage.persistent_root() / 'backups', op['operation_id'] + '/platform.sqlite3')
    if not database.is_file():
        raise ValueError('Metadata recovery backup is missing')
    with sqlite3.connect(database.resolve().as_uri() + '?mode=ro', uri=True) as db:
        if db.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
            raise ValueError('Metadata recovery backup is corrupt')
        row = db.execute('SELECT installation_id FROM installation').fetchone()
        found = db.execute('SELECT operation_id FROM operations WHERE operation_id=?', (op['operation_id'],)).fetchone()
        if not row or row[0] != Repository().state()['installation_id'] or not found:
            raise ValueError('Metadata backup belongs to another installation/operation')


def verify_reset(op):
    _verify_company_history(op)
    if op['payload'].get('scope') == 'legacy':
        return _verify_legacy_clear(op)
    if storage.state()['active_ship_id']:
        raise ValueError('Reset verification found an active ship')
    if storage.ship_root(op['ship_id']).exists():
        raise ValueError('Reset source ship directory unexpectedly exists')
    quarantine = storage.child(storage.persistent_root() / 'quarantine', op['operation_id'] + '/ship')
    if not quarantine.is_dir():
        raise ValueError('Reset quarantine is missing')
    content.verify_tree(quarantine, op['payload']['manifest'])
    if op['payload'].get('directories') is not None and content.directory_manifest(quarantine) != op['payload']['directories']:
        raise ValueError('Reset quarantine directory structure changed')
    verify_backup(op)


def verify_rollback(op):
    info = op['payload']['rollback']
    if storage.state()['generation'] != info['result_generation']:
        raise ValueError('Rollback result generation changed')
    if op['payload'].get('scope') == 'legacy':
        _same_files(storage.legacy_root(), op['payload']['legacy_targets'], op['payload']['manifest'])
        for ship, manifest in op['payload']['ship_manifests'].items():
            content.verify_tree(storage.ship_root(ship), manifest)
        _verify_legacy_backup(op)
    elif op['kind'] == 'reset':
        content.verify_tree(storage.ship_root(op['ship_id']), info['restore_manifest'])
        if info.get('directories') and content.directory_manifest(storage.ship_root(op['ship_id'])) != info['directories']:
            raise ValueError('Rollback directory structure changed')
        verify_backup(op)
    else:
        from migration_service import verify_original
        verify_original(op['payload']['plan'])
        if info.get('rejected_manifest') is not None:
            target = storage.child(storage.persistent_root() / 'quarantine', op['operation_id'] + '/rejected_ship')
            content.verify_tree(target, info['rejected_manifest'])


@storage_runtime.serialized
def rollback(operation_id, username, password, developer_local=False):
    fingerprint = verify_company(password, username, developer_local)
    repo = Repository()
    op = repo.operation(operation_id)
    if op['kind'] not in ('reset', 'migration'):
        raise ValueError('This operation has no storage rollback')
    if op['state'] == 'rolled_back' or (op['state'] == 'awaiting_restart' and op['step'] == 'rollback_restored'):
        return op
    if op['state'] in ('preview','cancelled'):
        raise ValueError('Cancel an unexecuted preview instead')
    if op['state'] != 'rolling_back':
        initial = op['payload'].get('installation_generation', op['payload']['before_metadata']['installation'][0]['generation'])
        current = repo.state()
        if current['generation'] not in (initial, initial+1) or current['active_ship_id'] not in (None, op['ship_id']):
            raise ValueError('A later storage operation superseded this rollback')
        if op['kind'] == 'migration' and op['payload'].get('company_sha256'):
            original = storage.legacy_root() / storage.SPECS['company_credential'][2]
            if fingerprint != op['payload']['company_sha256'] or content.sha(original) != fingerprint:
                raise ValueError('Company credential changed; explicit credential-preserving recovery is required')
        with storage_runtime.quiesce():
            root = storage.ship_root(op['ship_id']) if op['ship_id'] else None
            payload = op['payload']
            info = {'state':'intent', 'generation_before':current['generation'], 'actor':username,
                    'company_sha256':fingerprint, 'completed_files':[], 'completed_directories':[]}
            info.update(source_root=str(storage.persistent_root()/'quarantine'/operation_id/'ship'), target_root=str(root))
            if payload.get('scope') == 'legacy':
                info.update(source_root=str(storage.persistent_root()/'quarantine'/operation_id/'legacy'), target_root=str(storage.legacy_root()))
                _verify_legacy_backup(op)
            elif op['kind'] == 'reset':
                info['restore_manifest'] = payload['manifest']
                info['directories'] = payload.get('directories', [])
                verify_backup(op)
            else:
                from migration_service import verify_original
                verify_original(payload['plan'])
                info['rejected_manifest'] = content.tree_manifest(root) if root.exists() else None
            payload['rollback'] = info
            repo.update_operation(operation_id, state='rolling_back', step='rollback_intent', payload=payload, recovery_status='resumable')
            checkpoint('rollback_intent')
    return resume_rollback(operation_id)


@storage_runtime.serialized
def resume_rollback(operation_id):
    repo = Repository()
    op = repo.operation(operation_id)
    if op['state'] != 'rolling_back':
        return op
    payload, info = op['payload'], op['payload']['rollback']
    if content.sha(storage.resolve('company_credential')) != info['company_sha256']:
        raise ValueError('Company credential changed during rollback')
    if repo.state()['generation'] != info['generation_before']:
        raise ValueError('Rollback binding changed outside its journal')
    with storage_runtime.quiesce():
        root = storage.ship_root(op['ship_id']) if op['ship_id'] else None
        if op['kind'] == 'reset':
            _restore_company_history(op)
        if payload.get('scope') == 'legacy':
            _restore_legacy(op)
        elif op['kind'] == 'reset':
            source = storage.child(storage.persistent_root() / 'quarantine', operation_id + '/ship')
            backup = verify_backup(op)
            expected = info['restore_manifest']
            if source.exists():
                content.verify_tree(source, expected)
                if root.exists():
                    raise ValueError('Recovery source and destination both exist')
                os.replace(source, root)
                checkpoint('rollback_source_moved')
            else:
                verify_partial(root, expected)
                for name in info['directories']:
                    storage.child(root, name, writing=True).mkdir(parents=True, exist_ok=True)
                    if name not in info['completed_directories']:
                        info['completed_directories'].append(name)
                        repo.update_operation(operation_id, payload=payload, step='rollback_directories')
                    checkpoint('rollback_directory')
                for row in expected:
                    from file_safety import verified_copy
                    partial=storage.child(storage.persistent_root()/'backups',operation_id+'/restore_parts/'+__import__('hashlib').sha256(row['path'].encode()).hexdigest()+'.part',writing=True)
                    verified_copy(storage.child(backup,row['path']),storage.child(root,row['path']),row['size'],row['sha256'],partial,lambda:checkpoint('rollback_copy_chunk'))
                    if row['path'] not in info['completed_files']:
                        info['completed_files'].append(row['path'])
                        repo.update_operation(operation_id, payload=payload, step='rollback_files')
                    checkpoint('rollback_file')
            content.verify_tree(root, expected)
            if info['directories'] and content.directory_manifest(root) != info['directories']:
                raise ValueError('Restored directory structure does not match rollback intent')
            info['completed_files'] = [row['path'] for row in expected]
            info['completed_directories'] = info['directories']
        else:
            from migration_service import verify_original
            verify_original(payload['plan'])
            target = storage.child(storage.persistent_root() / 'quarantine', operation_id + '/rejected_ship')
            expected = info['rejected_manifest']
            if expected is not None:
                if root.exists():
                    content.verify_tree(root, expected)
                    if target.exists():
                        raise ValueError('Recovery quarantine already exists')
                    target.parent.mkdir(parents=True, exist_ok=True)
                    os.replace(root, target)
                    checkpoint('rollback_source_moved')
                content.verify_tree(target, expected)
        checkpoint('rollback_before_transaction')
        registration = payload['plan']['registration_id'] if op['kind'] == 'migration' else None
        repo.restore_logical(payload['before_metadata'], operation_id, payload, registration, payload.get('abandoned_operations'))
        checkpoint('rollback_after_transaction')
    return repo.operation(operation_id)
