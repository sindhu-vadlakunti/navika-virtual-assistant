"""Ship registration and stable membership identity; operational account JSON is retained."""
import hashlib
import json
import uuid
import os
from pathlib import Path
from platform_metadata import Repository, now
import storage_resolver as storage
import content_registry as content
import storage_runtime
from file_safety import atomic_json, restrict_file

ADMIN_ROLES = ("admin", "ship_superadmin")  # Ship administrators (see auth.ADMIN_ROLES).


def _key(value):
    return storage.uuid_text(value)

def _users():
    path = storage.legacy_root() / "data" / "users.json"
    return content.validate_json(path, "users")["users"] if path.exists() else []

def legacy_has_operational_data():
    if _users():
        return True
    for key in ("documents", "logbook", "conversations", "stock", "maintenance", "video_index", "devices", "visual_transport", "visual_guides", "validation"):
        path = storage.legacy_root() / storage.SPECS[key][2]
        if path.exists():
            value = content.validate_json(path, key)
            collections = ("files", "entries", "conversations", "stock", "movements", "tasks", "videos", "devices", "sessions", "events")
            if any(value.get(name) for name in collections):
                return True
    for name in ("media/uploaded_documents", "media/logbook_videos", "media/procedure_videos", "media/screenshots/quest-cast", "media/recordings/quest-cast", "data/ship_overrides"):
        if any(path.name != ".gitkeep" for path in content.walk(storage.legacy_root() / name)):
            return True
    # This also catches user-added images/videos while excluding files already
    # present in the shared Platform revisions and ignoring empty Git markers.
    return bool(content.inventory()["files"])

def company_bootstrap():
    for key in ("company_credential", "settings", "audit"):
        _, target, legacy = storage.SPECS[key]
        source = storage.legacy_root() / legacy
        destination = storage.child(storage.persistent_root() / "company", target)
        if key == 'company_credential' and Repository().state()['mode'] == 'legacy' and source.exists() and destination.exists() and content.sha(source) != content.sha(destination):
            raise ValueError('Persistent root contains a different company credential; select the correct root or recover it explicitly')
        if source.exists() and not destination.exists():
            content.safe_copy(source, destination)
            if key == "company_credential":
                restrict_file(destination)
    credential = storage.persistent_root() / "company" / storage.SPECS['company_credential'][1]
    if credential.exists():
        import auth
        username = auth.platform_username()  # never the Ship Super Admin name "superadmin"
        with Repository().transaction() as db:
            db.execute("INSERT OR IGNORE INTO accounts VALUES(?,?,'company',0,?)", (str(uuid.uuid4()), username, now()))

def initialize_tree(ship_id, operation_id):
    root = storage.ship_root(ship_id)
    root.mkdir(parents=True, exist_ok=True)
    marker = root / "storage_identity.json"
    expected = {"ship_id": ship_id, "installation_id": Repository().state()["installation_id"], "operation_id": operation_id}
    if marker.exists():
        if json.loads(marker.read_text(encoding='utf-8')) != expected:
            raise ValueError("Existing storage belongs to another registration")
    else:
        atomic_json(marker, expected)
    for name in storage.SHIP_DIRECTORIES:
        storage.child(root, name, writing=True).mkdir(parents=True, exist_ok=True)
    return root

def reference_ready():
    repo = Repository()
    with repo.connection() as db:
        row = db.execute("SELECT value FROM platform_values WHERE key='reference_ready'").fetchone()
    return bool(row and json.loads(row[0]))

def seed_references(ship_id):
    """Seed non-media reference copies; shared media remains company-owned.

    The image and video loaders serve their immutable Platform revision in
    place. Copying those assets into a ship tree would make a ship reset
    quarantine default content along with operational data.
    """
    source = storage.persistent_root() / "company" / "revisions"
    target = storage.ship_root(ship_id)
    # Default images/videos and runtime TTS cache are read from their shared
    # Platform locations. Never seed per-ship copies during registration.

@storage_runtime.serialized
def register(display_name, request_key, usernames=None, first_admin=None, prepare=False):
    repo = Repository()
    repo.initialize()
    request_key = _key(request_key)
    name = str(display_name).strip()
    if not name or len(name) > 120 or any(ord(char) < 32 for char in name):
        raise ValueError("Give the ship a display name of 1–120 printable characters")
    usernames = sorted(set(usernames or []))
    if first_admin:
        import auth
        username = str(first_admin.get('username','')).strip()
        if not username or len(username) > 128 or username != first_admin.get('username') or auth.is_reserved_platform_name(username):
            raise ValueError('Choose a distinct operational administrator username')
        if prepare:
            raise ValueError('Migration preparation requires approval of existing accounts; do not supply a new first administrator')
    request = {"display_name": name, "usernames": usernames, "first_admin": (first_admin or {}).get("username"), "prepare": bool(prepare)}
    request_hash = content.digest(request)
    with repo.transaction() as db:
        row = db.execute("SELECT * FROM operations WHERE kind='registration' AND request_key=?", (request_key,)).fetchone()
        if row:
            op = repo.decode_operation(row)
            if op["payload"]["request_hash"] != request_hash:
                raise ValueError("Registration retry does not match its original request")
        else:
            if db.execute("SELECT 1 FROM ships WHERE status NOT IN ('reset','rolled_back')").fetchone():
                raise ValueError("This installation already has a local or incomplete ship registration")
            if repo.state()['mode'] == 'legacy' and legacy_has_operational_data() and not prepare:
                raise ValueError("Existing operational data requires migration preview/rehearsal; use preparation mode")
            ship_id, operation_id = str(uuid.uuid4()), str(uuid.uuid4())
            payload = {**request, "request_hash": request_hash,
                       "account_ids": {username: str(uuid.uuid4()) for username in usernames}}
            if first_admin:
                payload["account_ids"][first_admin["username"]] = str(uuid.uuid4())
            db.execute("INSERT INTO ships VALUES(?,?,'initializing',?,'{}')", (ship_id, name, now()))
            db.execute("INSERT INTO operations(operation_id,kind,request_key,ship_id,state,step,started_at,updated_at,payload) VALUES(?,'registration',?,?,'running','allocated',?,?,?)",
                       (operation_id, request_key, ship_id, now(), now(), json.dumps(payload)))
            op = {"operation_id": operation_id, "ship_id": ship_id, "payload": payload}
    operation_id, ship_id = op["operation_id"], op["ship_id"]
    if op.get("state") in ("complete", "awaiting_restart"):
        return repo.operation(operation_id)
    try:
        with storage_runtime.quiesce(), storage.internal(candidate=ship_id):
            root = initialize_tree(ship_id, operation_id)
            company_bootstrap()
            repo.update_operation(operation_id, step="storage_initialized")
            if prepare:
                repo.update_operation(operation_id, state="incomplete", step="awaiting_migration", recovery_status="retryable")
                return repo.operation(operation_id)
            if not reference_ready():
                repo.update_operation(operation_id, state="incomplete", step="awaiting_reference_approval", recovery_status="retryable")
                return repo.operation(operation_id)
            users_file = root / storage.SPECS["users"][1]
            if users_file.exists():
                users = content.validate_json(users_file, "users")["users"]
            else:
                legacy = {row["username"]: row for row in _users()} if repo.state()['mode'] == 'legacy' else {}
                if any(username not in legacy for username in usernames):
                    raise ValueError("An approved operational account was not found")
                users = [legacy[username] for username in usernames]
                if first_admin:
                    import auth
                    if not first_admin.get("username") or first_admin["username"] in legacy:
                        raise ValueError("Choose a distinct first ship administrator username")
                    password = first_admin.get("password", "")
                    if len(password) < 14 or len(password.encode()) > 72:
                        raise ValueError("First administrator password requires 14+ characters and at most 72 UTF-8 bytes")
                    # The first account bound to a new ship is its Ship Super Admin.
                    users.append({"username": first_admin["username"], "full_name": first_admin.get("full_name") or first_admin['username'],
                                  "role": "ship_superadmin", "permissions": [], "password": auth._hash_password(password)})
                if not any(user.get("role") in ADMIN_ROLES for user in users):
                    raise ValueError("Select or create the first ship administrator")
                atomic_json(users_file, {"users": users}, private=True)
            install_memberships(ship_id, users, op["payload"]["account_ids"])
            seed_references(ship_id)
            content.verify_defaults()
            validate_ship(ship_id)
            payload = {**op['payload'], 'company_sha256':content.sha(storage.persistent_root() / 'company' / storage.SPECS['company_credential'][1])}
            with repo.transaction() as db:
                db.execute("INSERT INTO platform_values VALUES('company_history_ready','true') ON CONFLICT(key) DO NOTHING")
                db.execute("UPDATE ships SET status='verifying' WHERE ship_id=?", (ship_id,))
                db.execute("UPDATE installation SET mode='managed',active_ship_id=?,generation=generation+1,maintenance=1 WHERE singleton=1", (ship_id,))
                db.execute("UPDATE operations SET state='awaiting_restart',step='binding_switched',recovery_status='restart_verification',payload=?,updated_at=? WHERE operation_id=?", (json.dumps(payload),now(),operation_id))
            return repo.operation(operation_id)
    except Exception as exc:
        repo.update_operation(operation_id, state="incomplete", step="initialization_failed", error=safe_error(exc), recovery_status="retryable")
        raise

def safe_error(exc):
    # No credential/body values are included in journal errors.
    return type(exc).__name__ + ": " + (str(exc) if isinstance(exc, (ValueError, storage.StorageError)) else "Filesystem/service operation failed; inspect protected local logs")

def install_memberships(ship_id, users, account_ids):
    repo = Repository()
    with repo.transaction() as db:
        for user in users:
            username = user["username"]
            account_id = account_ids[username]
            db.execute("INSERT OR IGNORE INTO accounts VALUES(?,?,'operational',0,?)", (account_id, username, now()))
            db.execute("INSERT INTO memberships VALUES(?,?,?,?,1,1) ON CONFLICT(account_id,ship_id) DO UPDATE SET role=excluded.role,permissions=excluded.permissions,active=1",
                       (account_id, ship_id, user["role"], json.dumps(user.get("permissions", []), sort_keys=True)))

def validate_ship(ship_id):
    root = storage.ship_root(ship_id)
    marker = json.loads((root / "storage_identity.json").read_text(encoding='utf-8'))
    if marker["ship_id"] != ship_id or marker["installation_id"] != Repository().state()["installation_id"]:
        raise ValueError("Ship storage identity does not match its metadata")
    users = content.validate_json(root / storage.SPECS["users"][1], "users")["users"]
    if not any(row.get("role") in ADMIN_ROLES for row in users):
        raise ValueError("A ship administrator is required")
    if not any(user.get('role') in ADMIN_ROLES and Repository().membership(user['username'], ship_id) for user in users):
        raise ValueError('An active ship administrator membership is required')
    for user in users:
        if not Repository().account(user['username']):
            raise ValueError('Operational account identity is missing')
    for key in content.JSON_SHAPES:
        if storage.SPECS[key][0] == "ship":
            file = root / storage.SPECS[key][1]
            if file.exists():
                content.validate_json(file, key)
    return True

def save_accounts(users, writer):
    """Journal the JSON/SQLite boundary; unfinished account writes recover at startup."""
    repo = Repository()
    current = storage.state()
    if current["mode"] == "legacy" or storage._candidate.get():
        return writer()
    ship_id = current["active_ship_id"]
    if not ship_id:
        raise storage.StorageError("No local ship exists")
    if not any(user.get('role') in ADMIN_ROLES and repo.membership(user['username'], ship_id) for user in users):
        raise ValueError('The last active ship administrator must remain an administrator')
    operation_id = str(uuid.uuid4())
    file = storage.resolve("users")
    before = file.read_bytes() if file.exists() else b'{"users":[]}'
    recovery = storage.child(storage.persistent_root() / "backups", operation_id + '/accounts')
    recovery.mkdir(parents=True, exist_ok=False)
    before_file = recovery / "users.before.json"
    before_file.touch(exist_ok=False)
    restrict_file(before_file)
    with before_file.open('wb') as output:
        output.write(before)
        output.flush()
        os.fsync(output.fileno())
    if content.sha(before_file) != hashlib.sha256(before).hexdigest():
        raise OSError('Account backup verification failed')
    ids = {}
    for user in users:
        account = repo.account(user["username"])
        ids[user["username"]] = account["account_id"] if account else str(uuid.uuid4())
    payload = {"before_sha256": hashlib.sha256(before).hexdigest(), "before_file": str(before_file.relative_to(storage.persistent_root())),
               "accounts": ids, "new_accounts": [name for name in ids if not repo.account(name)],
               "after_sha256": hashlib.sha256(json.dumps({'users': users}, ensure_ascii=False, indent=2).encode('utf-8')).hexdigest()}
    with repo.transaction() as db:
        db.execute("INSERT INTO operations(operation_id,kind,request_key,ship_id,state,step,started_at,updated_at,payload) VALUES(?,'accounts',?,?,'running','before_json',?,?,?)",
                   (operation_id, operation_id, ship_id, now(), now(), json.dumps(payload)))
    try:
        writer()
        if content.sha(file) != payload['after_sha256']:
            raise ValueError('Account write did not match its journal')
        repo.update_operation(operation_id, step="json_committed", payload=payload)
        _finish_accounts(repo.operation(operation_id), users)
    except Exception:
        if content.sha(file) == payload['before_sha256']:
            repo.update_operation(operation_id, state='rolled_back', step='unchanged_json')
        else:
            repo.set_maintenance(True)
        raise

def _finish_accounts(op, users):
    repo = Repository()
    names = {row["username"] for row in users}
    with repo.transaction() as db:
        for account in db.execute("SELECT account_id,username FROM accounts WHERE kind='operational' AND retired=0").fetchall():
            if account['username'] not in names:
                db.execute('UPDATE accounts SET retired=1 WHERE account_id=?', (account['account_id'],))
                db.execute('UPDATE memberships SET active=0,revision=revision+1 WHERE account_id=?', (account['account_id'],))
        existing = db.execute("SELECT a.username,a.account_id,m.role,m.permissions,m.revision,m.active FROM accounts a JOIN memberships m USING(account_id) WHERE m.ship_id=? AND a.retired=0", (op["ship_id"],)).fetchall()
        for row in existing:
            if row["username"] not in names:
                db.execute("UPDATE accounts SET retired=1 WHERE account_id=?", (row["account_id"],))
                db.execute("UPDATE memberships SET active=0,revision=revision+1 WHERE account_id=? AND ship_id=?", (row["account_id"], op["ship_id"]))
        for user in users:
            aid = op["payload"]["accounts"][user["username"]]
            db.execute("INSERT OR IGNORE INTO accounts VALUES(?,?,'operational',0,?)", (aid, user["username"], now()))
            permissions = json.dumps(user.get("permissions", []), sort_keys=True)
            old = next((row for row in existing if row["account_id"] == aid), None)
            if old is None and user['username'] not in op['payload'].get('new_accounts', []):
                continue  # Preserved legacy accounts require explicit membership approval.
            revision = old["revision"] + int(old["role"] != user["role"] or old["permissions"] != permissions) if old else 1
            db.execute("INSERT INTO memberships VALUES(?,?,?,?,?,?) ON CONFLICT(account_id,ship_id) DO UPDATE SET role=excluded.role,permissions=excluded.permissions,revision=excluded.revision,active=excluded.active",
                       (aid, op["ship_id"], user["role"], permissions, revision, old['active'] if old else 1))
        db.execute("UPDATE operations SET state='complete',step='memberships_committed',updated_at=?,error=NULL WHERE operation_id=?", (now(), op["operation_id"]))

@storage_runtime.serialized
def set_membership(username, active):
    import auth
    import sessions
    repo = Repository()
    current = repo.state()
    ship_id = current['active_ship_id']
    if current['mode'] != 'managed' or not ship_id or current['maintenance']:
        raise ValueError('Membership changes require a ready local ship')
    with auth._accounts_lock:
        user = next((row for row in auth._load_users() if row['username'] == username), None)
        if not user:
            raise ValueError('Operational account not found')
        account = repo.account(username)
        if not account or account['kind'] != 'operational':
            raise ValueError('Operational account identity not found')
        with repo.transaction() as db:
            member = db.execute('SELECT * FROM memberships WHERE account_id=? AND ship_id=?', (account['account_id'], ship_id)).fetchone()
            if not active and member and member['active'] and member['role'] in ADMIN_ROLES:
                count = db.execute("SELECT COUNT(*) FROM memberships WHERE ship_id=? AND role IN ('admin','ship_superadmin') AND active=1", (ship_id,)).fetchone()[0]
                if count <= 1:
                    raise ValueError('The last active ship administrator cannot lose membership')
            if not active and member and member['active'] and member['role'] == 'ship_superadmin':
                count = db.execute("SELECT COUNT(*) FROM memberships WHERE ship_id=? AND role='ship_superadmin' AND active=1", (ship_id,)).fetchone()[0]
                if count <= 1:
                    raise ValueError('The last active Ship Super Admin cannot lose membership')
            db.execute('INSERT INTO memberships VALUES(?,?,?,?,1,?) ON CONFLICT(account_id,ship_id) DO UPDATE SET active=excluded.active,revision=memberships.revision+1,role=excluded.role,permissions=excluded.permissions',
                       (account['account_id'], ship_id, user['role'], json.dumps(user.get('permissions', []), sort_keys=True), int(active)))
        sessions.invalidate_all_for_user(username)
    return {'username': username, 'active': bool(active)}

def recover_accounts():
    repo = Repository()
    if not repo.exists():
        return
    recovered = False
    for op in repo.operations():
        if op["kind"] != "accounts" or op["state"] in ('complete','rolled_back'):
            continue
        file = storage.ship_root(op["ship_id"]) / storage.SPECS["users"][1]
        actual = content.sha(file)
        if op["payload"].get("after_sha256") == actual:
            _finish_accounts(op, content.validate_json(file, "users")["users"])
            recovered = True
        elif op["payload"]["before_sha256"] == actual:
            repo.update_operation(op["operation_id"], state="rolled_back", step="unchanged_json")
            recovered = True
        else:
            repo.set_maintenance(True)
            repo.update_operation(op["operation_id"], state="recovery_required", error="Account JSON/metadata commit was interrupted; restore the verified users.before.json snapshot", recovery_status="manual")
            raise storage.StorageError("Account synchronization requires recovery")
    if recovered and not any(op['state'] in ('running','awaiting_restart','recovery_required','preview') for op in repo.operations()):
        repo.set_maintenance(False)


@storage_runtime.serialized
def boot_verify():
    repo = Repository()
    if not repo.exists():
        return
    marker = storage.ensure_root()
    if marker['installation_id'] != repo.state()['installation_id']:
        raise ValueError('Persistent root identity does not match platform metadata')
    storage.capture_startup_binding()
    import platform_recovery as recovery
    for op in repo.operations():
        if op['state'] == 'rolling_back':
            recovery.resume_rollback(op['operation_id'])
    storage.capture_startup_binding()
    recover_accounts()
    current = repo.state()
    pending = [op for op in repo.operations() if op['state'] == 'awaiting_restart']
    # Recover the old split-commit state observed in the Phase 2 review.
    if not pending and current['maintenance']:
        with repo.connection() as db:
            row = db.execute('SELECT status FROM ships WHERE ship_id=?', (current['active_ship_id'],)).fetchone()
        if row and row['status'] == 'verifying':
            pending = [op for op in repo.operations() if op['ship_id'] == current['active_ship_id'] and op['step'] == 'restart_verified' and op['state'] in ('complete','rolled_back')]
            pending = pending[:1]
        elif not current['active_ship_id'] and current['mode'] == 'managed':
            with repo.connection() as db:
                finalized = db.execute("SELECT value FROM platform_values WHERE key='finalized_generation'").fetchone()
            if not finalized or int(finalized[0]) != current['generation']:
                pending = [op for op in repo.operations() if op['kind'] == 'reset' and op['state'] == 'complete' and op['step'] == 'restart_verified' and op['payload'].get('installation_generation', -2) + 1 == current['generation']][:1]
    if not pending:
        return
    content.verify_defaults()
    credential = storage.resolve('company_credential')
    import auth
    value = json.loads(credential.read_text(encoding='utf-8'))
    if not auth._is_hashed(value.get('password', '')):
        raise ValueError('Company credential verification failed')
    if current['active_ship_id']:
        validate_ship(current['active_ship_id'])
    for op in pending:
        rolling_back = op['step'] == 'rollback_restored' or op['recovery_status'] == 'rollback_verification' or bool(op['payload'].get('rollback'))
        if rolling_back:
            recovery.verify_rollback(op)
        elif op['kind'] == 'reset':
            recovery.verify_reset(op)
        expected = op['payload'].get('company_sha256')
        if expected and content.sha(credential) != expected:
            raise ValueError('Company credential changed during lifecycle operation')
    recovery.checkpoint('boot_before_transaction')
    with repo.transaction() as db:
        if db.execute('SELECT generation FROM installation').fetchone()[0] != current['generation']:
            raise ValueError('Binding changed during restart verification')
        for op in pending:
            rolled = bool(op['payload'].get('rollback'))
            db.execute("UPDATE operations SET state=?,step='restart_verified',recovery_status='verified',error=NULL,updated_at=? WHERE operation_id=?",
                       ('rolled_back' if rolled else 'complete', now(), op['operation_id']))
        if current['active_ship_id']:
            db.execute("UPDATE ships SET status='ready' WHERE ship_id=?", (current['active_ship_id'],))
        db.execute('UPDATE installation SET maintenance=0 WHERE singleton=1')
        db.execute("INSERT INTO platform_values VALUES('finalized_generation',?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (str(current['generation']),))
    recovery.checkpoint('boot_after_transaction')
