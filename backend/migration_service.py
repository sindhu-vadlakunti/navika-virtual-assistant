"""Legacy inventory/rehearsal/activation. No migration occurs on import or startup."""
import json
import uuid
from pathlib import Path
from urllib.parse import unquote
from platform_metadata import Repository, now
import content_registry as content
import storage_resolver as storage
import storage_runtime
import platform_recovery as recovery
import ship_registry
from file_safety import atomic_json, restrict_file

def preview(registration_id):
    repo = Repository()
    if not repo.state()["maintenance"]:
        raise ValueError("Enter maintenance before taking a consistent migration inventory")
    registration = repo.operation(registration_id)
    if registration["kind"] != "registration" or registration["state"] == "complete":
        raise ValueError("Choose an incomplete local ship registration")
    plan = content.inventory()
    return {**plan, "registration_id": registration_id, "ship_id": registration["ship_id"],
            "approved_usernames": registration["payload"]["usernames"]}

def verify_original(plan):
    root = storage.legacy_root()
    for row in plan["files"]:
        source = storage.child(root, row["path"])
        if not source.is_file() or source.stat().st_size != row["size"] or content.sha(source) != row["sha256"]:
            raise ValueError("Original installation changed since the approved inventory")
    current = content.inventory()
    if {row['path'] for row in current['files']} != {row['path'] for row in plan['files']}:
        raise ValueError('Files were added/removed after the approved inventory')
    return True

def _target(ship_id, row):
    resource = content.locate(row["path"])
    classification = row["classification"]
    if classification == "quarantine":
        return None
    if resource:
        key, scope, target = resource
        if key == 'dataset' and classification in ('ship','runtime'):
            return storage.ship_root(ship_id) / 'images' / row['path'].removeprefix('data/')
        if scope == "ship":
            return storage.ship_root(ship_id) / target
        return storage.persistent_root() / "company" / target
    return storage.persistent_root() / "company" / "revisions" / row["path"]

@storage_runtime.serialized
def rehearse(registration_id, inventory_id, decisions, request_key):
    repo = Repository()
    if not repo.state()["maintenance"]:
        raise ValueError("Maintenance mode is required for rehearsal")
    request_key = storage.uuid_text(request_key)
    with repo.connection() as db:
        prior = db.execute("SELECT operation_id FROM operations WHERE kind='migration' AND request_key=?", (request_key,)).fetchone()
    if prior:
        return resume_rehearsal(prior[0])
    plan = preview(registration_id)
    if plan["inventory_id"] != inventory_id:
        raise ValueError("Migration inventory is stale; preview and approve it again")
    approved = content.approve(plan, decisions)
    approved["registration_id"], approved["ship_id"] = registration_id, plan["ship_id"]
    users_file = storage.legacy_root() / "data" / "users.json"
    users = content.validate_json(users_file, "users")["users"] if users_file.exists() else []
    selected = set(repo.operation(registration_id)["payload"]["usernames"])
    if not selected.issubset({row["username"] for row in users}):
        raise ValueError("Selected legacy accounts are missing")
    if not any(row["role"] in ("admin", "ship_superadmin") and row["username"] in selected for row in users):
        raise ValueError("Approve at least one existing ship administrator")
    accounts = {row['username']: (repo.account(row['username']) or {}).get('account_id', str(uuid.uuid4())) for row in users}
    import auth
    company_username = auth.platform_username()
    company_account = repo.account(company_username)
    if not company_account or company_account['kind'] != 'company':
        raise ValueError('Company account identity is required before rehearsal')
    accounts[company_username] = company_account['account_id']
    orphan_names = set()
    conversation_file = storage.legacy_root() / "data" / "conversations.json"
    if conversation_file.exists():
        for item in content.validate_json(conversation_file, "conversations")["conversations"]:
            owner = item.get("user_id")
            if not isinstance(owner, str) or not owner:
                raise ValueError("Conversation has no attributable owner")
            if owner not in accounts:
                accounts[owner] = str(uuid.uuid4())
                orphan_names.add(owner)
    payload = {"plan": approved, "accounts": accounts, "company_username":company_username, "orphan_owners": sorted(orphan_names),
               "approved_usernames": sorted(selected), "before_metadata": repo.logical_snapshot()}
    op = recovery.operation("migration", plan["ship_id"], payload, request_key)
    return resume_rehearsal(op["operation_id"])

@storage_runtime.serialized
def resume_rehearsal(operation_id):
    repo = Repository()
    op = repo.operation(operation_id)
    if op["kind"] != "migration":
        raise ValueError("Not a migration operation")
    if op['state'] in ('rolled_back','cancelled'):
        raise ValueError('Create a new rehearsal request after rollback')
    if op["state"] in ("rehearsed", "awaiting_restart", "complete"):
        return op
    try:
        with storage_runtime.quiesce():
            plan = op["payload"]["plan"]
            verify_original(plan)
            destination = storage.child(storage.persistent_root() / "staging", operation_id + "/source")
            destination.mkdir(parents=True, exist_ok=True)
            restrict_file(destination.parent)
            repo.update_operation(operation_id, state="running", step="verified_backup")
            for row in plan["files"]:
                content.safe_copy(storage.child(storage.legacy_root(), row["path"]), storage.child(destination, row["path"]))
            verify_original(plan)
            expected = sorted(
                ({"path": row["path"], "size": row["size"], "sha256": row["sha256"]} for row in plan["files"]),
                key=lambda row: row["path"],
            )
            content.verify_tree(destination, expected)
            backup = storage.child(storage.persistent_root() / "backups", operation_id + "/legacy")
            backup.mkdir(parents=True, exist_ok=True)
            restrict_file(backup)
            for row in plan["files"]:
                content.safe_copy(destination / row["path"], backup / "files" / row["path"])
            content.verify_tree(backup / "files", expected)
            atomic_json(backup / "manifest.json", {"files": expected, "inventory_id": plan["inventory_id"]}, private=True)
            recovery.backup_metadata(operation_id)
            report = validate_rehearsal(op, destination)
            payload = {**op["payload"], "report": report, "source_manifest": expected}
            repo.update_operation(operation_id, state="rehearsed", step="staging_validated", payload=payload, recovery_status="activation_available")
            return repo.operation(operation_id)
    except Exception as exc:
        repo.update_operation(operation_id, state="incomplete", step="rehearsal_failed", error=ship_registry.safe_error(exc), recovery_status="retryable")
        raise

def validate_rehearsal(op, source):
    report = {"counts": {}, "preserved": ["Logbook serials/IDs/timestamps", "stock state and ledger", "maintenance histories",
                                         "document IDs/URLs", "video relative-path IDs", "usernames/password hashes/roles/permissions"],
              "transformations": ["Add stable account_id to conversation ownership; preserve user_id and all historical fields"],
              "orphan_conversation_owners": op["payload"]["orphan_owners"]}
    for row in op["payload"]["plan"]["files"]:
        key = row["resource"]
        if row['classification'] != 'quarantine' and row['path'].lower().endswith('.json'):
            json.loads((source / row['path']).read_text(encoding='utf-8-sig'))
        if key in content.JSON_SHAPES and row["path"] == storage.SPECS[key][2]:
            data = content.validate_json(source / row["path"], key)
            report["counts"][key] = {name: len(value) for name, value in data.items() if isinstance(value, (list, dict))}
    def require_file(url):
        if not isinstance(url, str):
            return
        prefixes = {"/static/uploaded_documents/": "media/uploaded_documents/",
                    "/static/logbook_videos/": "media/logbook_videos/",
                    "/static/procedure-videos/": "media/procedure_videos/",
                    "/static/Processed_Dataset/": "data/Processed_Dataset/",
                    '/static/branding/':'Logo/', '/static/assets/spare-parts/':'web/assets/spare-parts/',
                    'media/tts_cache/':'media/tts_cache/'}
        for prefix, legacy in prefixes.items():
            if url.startswith(prefix):
                relative = legacy + unquote(url.split("?", 1)[0][len(prefix):])
                planned = next((row for row in op['payload']['plan']['files'] if row['path'] == relative), None)
                if planned is None:
                    # Reference URLs resolve from shared Platform revisions and
                    # are intentionally absent from the ship-owned manifest.
                    tail = relative[len(legacy):]
                    shared_root = None
                    if prefix == "/static/Processed_Dataset/":
                        shared_root = storage.persistent_root() / "company" / "revisions" / "data" / "Processed_Dataset"
                    elif prefix == "/static/procedure-videos/":
                        shared_root = storage.persistent_root() / "company" / "revisions" / "media" / "procedure_videos"
                    elif prefix == "/static/uploaded_documents/":
                        shared_root = storage.persistent_root() / "company" / "revisions" / "documents" / "files"
                        tail = Path(tail).name
                    elif prefix == "/static/branding/":
                        shared_root = storage.persistent_root() / "company" / "revisions" / "Logo"
                    elif prefix == "/static/assets/spare-parts/":
                        shared_root = storage.persistent_root() / "company" / "revisions" / "web" / "assets" / "spare-parts"
                    shared = storage.child(shared_root, tail) if shared_root is not None else None
                    if shared is not None and shared.is_file():
                        return
                    raise ValueError('A referenced operational file is excluded from activation')
                if planned['classification'] == 'quarantine':
                    raise ValueError('A referenced operational file is excluded from activation')
                if not storage.child(source, relative).is_file():
                    raise ValueError("A registered document/video/media link is missing")
    def links(value):
        if isinstance(value, dict):
            for child in value.values(): links(child)
        elif isinstance(value, list):
            for child in value: links(child)
        elif isinstance(value, str): require_file(value)
    for key in ("documents", "logbook", "conversations"):
        file = source / storage.SPECS[key][2]
        if file.exists():
            links(json.loads(file.read_text(encoding="utf-8-sig")))
    videos = source / storage.SPECS["videos"][2]
    index = source / storage.SPECS["video_index"][2]
    if index.exists():
        import hashlib
        ids = {hashlib.sha256(path.relative_to(videos).as_posix().encode()).hexdigest()[:32] for path in content.walk(videos)}
        if set(json.loads(index.read_text(encoding='utf-8'))["videos"]) - ids:
            raise ValueError("Video metadata refers to a missing/renamed video")
    report["file_count"] = len(op["payload"]["plan"]["files"])
    return report

@storage_runtime.serialized
def activate(operation_id, username, password, confirmation, developer_local=False):
    repo = Repository()
    op = repo.operation(operation_id)
    if op["kind"] != "migration":
        raise ValueError("Not a migration operation")
    if op["state"] in ("awaiting_restart", "complete"):
        return op
    if op["state"] not in ('rehearsed', 'recovery_required', 'running') or 'source_manifest' not in op['payload']:
        raise ValueError("A successful rehearsal is required before activation")
    if confirmation != "ACTIVATE " + op["ship_id"]:
        raise ValueError("Typed migration activation confirmation does not match")
    fingerprint = recovery.verify_company(password, username, developer_local)
    source = storage.child(storage.persistent_root() / "staging", operation_id + "/source")
    plan = op["payload"]["plan"]
    try:
        with storage_runtime.quiesce():
            verify_original(plan)
            content.verify_tree(source, op["payload"]["source_manifest"])
            ship = ship_registry.initialize_tree(op["ship_id"], plan["registration_id"])
            repo.update_operation(operation_id, state='running', step='activation_copy')
            for row in plan["files"]:
                destination = _target(op["ship_id"], row)
                if destination is None:
                    destination = storage.child(storage.persistent_root() / "quarantine", operation_id + "/ambiguous/" + row["path"])
                if row['resource'] == 'conversations':
                    expected = content.validate_json(source / row['path'], 'conversations')
                    for item in expected['conversations']:
                        item['account_id'] = op['payload']['accounts'][item['user_id']]
                    company_records = {**expected, 'conversations':[item for item in expected['conversations'] if item['user_id'] == op['payload']['company_username']]}
                    expected['conversations'] = [item for item in expected['conversations'] if item['user_id'] != op['payload']['company_username']]
                    if destination.exists() and json.loads(destination.read_text(encoding='utf-8')) not in (expected, content.validate_json(source / row['path'], 'conversations')):
                        raise ValueError('Conversation recovery destination contains unrelated data')
                    atomic_json(destination, expected, private=True)
                    company_file = storage.resolve('company_conversations')
                    with repo.connection() as db:
                        ready = db.execute("SELECT 1 FROM platform_values WHERE key='company_history_ready'").fetchone()
                    if not ready:
                        if company_file.exists() and json.loads(company_file.read_text(encoding='utf-8')) != company_records:
                            raise ValueError('Company conversation destination contains unknown data')
                        atomic_json(company_file, company_records, private=True)
                elif row['resource'] == 'audit' and destination.exists():
                    if not destination.read_bytes().startswith((source / row['path']).read_bytes()):
                        raise ValueError('Company audit does not contain the verified legacy history; preserve both streams for explicit recovery')
                elif row['resource'] != 'devices':
                    content.safe_copy(source / row["path"], destination)
                if row['resource'] == 'devices':
                    data = content.validate_json(source / row['path'], 'devices')
                    next_generation = repo.state()['generation'] + 1
                    for item in data['devices'].values():
                        owner = item['username']
                        aid = op['payload']['accounts'].get(owner)
                        company_account = repo.account(owner)
                        company_id = company_account['account_id'] if company_account and company_account['kind'] == 'company' else None
                        item.update(ship_id=op['ship_id'], account_id=aid or company_id, membership_revision=1 if aid and owner != op['payload']['company_username'] else None, storage_generation=next_generation, authorization_epoch=storage.device_epoch())
                    if destination.exists() and json.loads(destination.read_text(encoding='utf-8')) not in (data, content.validate_json(source / row['path'], 'devices')):
                        raise ValueError('Device recovery destination contains unrelated data')
                    atomic_json(destination, data, private=True)
                if row["path"] in ("backend/.superadmin.json", "backend/.devices.json", "data/users.json"):
                    restrict_file(destination)
                # Only additional images absent from the shared default revision
                # can enter this operational plan and become ship-local.
                if row['classification'] != 'quarantine' and row["resource"] == "dataset" and (source / row["path"]).suffix.lower() != ".json":
                    content.safe_copy(source / row["path"], ship / "images" / row["path"].removeprefix("data/"))
            repo.update_operation(operation_id, state="running", step="copied")
            payload = op["payload"]
            users = content.validate_json(ship / storage.SPECS["users"][1], "users")["users"]
            with repo.transaction() as db:
                for user in users:
                    db.execute("INSERT OR IGNORE INTO accounts VALUES(?,?,'operational',0,?)", (payload["accounts"][user["username"]], user["username"], now()))
                for orphan in payload["orphan_owners"]:
                    db.execute("INSERT OR IGNORE INTO accounts VALUES(?,?,'orphan',1,?)", (payload["accounts"][orphan], orphan, now()))
            selected = [user for user in users if user["username"] in payload["approved_usernames"]]
            ship_registry.install_memberships(op["ship_id"], selected, payload["accounts"])
            version = content.publish(plan, source)
            payload = {**payload, 'published_version': version}
            repo.update_operation(operation_id, payload=payload)
            with repo.transaction() as db:
                db.execute("INSERT INTO platform_values VALUES('reference_ready','true') ON CONFLICT(key) DO UPDATE SET value='true'")
            ship_registry.validate_ship(op["ship_id"])
            content.verify_defaults()
            if content.sha(storage.persistent_root() / "company" / storage.SPECS["company_credential"][1]) != fingerprint:
                raise ValueError("Company credential copy verification failed")
            payload = {**payload, "published_version": version, "company_sha256": fingerprint}
            # Persist recovery information before switching the binding.
            repo.update_operation(operation_id, step="validated", payload=payload)
            with repo.transaction() as db:
                db.execute("UPDATE ships SET status='verifying' WHERE ship_id=?", (op["ship_id"],))
                db.execute("UPDATE installation SET mode='managed',active_ship_id=?,generation=generation+1,maintenance=1 WHERE singleton=1", (op["ship_id"],))
                db.execute("INSERT INTO platform_values VALUES('company_history_ready','true') ON CONFLICT(key) DO NOTHING")
                db.execute("UPDATE operations SET state='awaiting_restart',step='binding_switched',recovery_status='restart_verification',updated_at=? WHERE operation_id=?", (now(), operation_id))
                db.execute("UPDATE operations SET state='complete',step='migration_initialized' WHERE operation_id=?", (plan["registration_id"],))
            return repo.operation(operation_id)
    except Exception as exc:
        repo.update_operation(operation_id, state="recovery_required", error=ship_registry.safe_error(exc), recovery_status="retry_or_rollback")
        raise

