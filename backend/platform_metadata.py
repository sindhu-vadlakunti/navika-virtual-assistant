"""Versioned platform metadata only; domain records remain in their existing JSON stores."""
import json
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

SCHEMA_VERSION = 1

def now():
    return datetime.now(timezone.utc).isoformat()

class MetadataError(RuntimeError):
    pass

class Repository:
    def __init__(self, root=None):
        if root is None:
            from storage_resolver import persistent_root
            root = persistent_root()
        self.root = Path(root)
        self.path = self.root / "company" / "platform.sqlite3"

    def exists(self):
        return self.path.is_file()

    def initialize(self):
        from storage_resolver import checked, ensure_root
        identity = ensure_root(self.root)
        checked(self.path, self.root, writing=True)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        from file_safety import restrict_file
        restrict_file(self.root)
        restrict_file(self.path.parent)
        with self.transaction() as db:
            version = db.execute("PRAGMA user_version").fetchone()[0]
            if version not in (0, SCHEMA_VERSION):
                raise MetadataError("Unsupported metadata schema; upgrade/recovery is required")
            statements = [
                "CREATE TABLE IF NOT EXISTS ships (ship_id TEXT PRIMARY KEY, display_name TEXT NOT NULL, status TEXT NOT NULL, created_at TEXT NOT NULL, metadata TEXT NOT NULL DEFAULT '{}')",
                "CREATE UNIQUE INDEX IF NOT EXISTS one_local_ship ON ships ((1)) WHERE status NOT IN ('reset','rolled_back')",
                "CREATE TABLE IF NOT EXISTS installation (singleton INTEGER PRIMARY KEY CHECK(singleton=1), installation_id TEXT NOT NULL UNIQUE, mode TEXT NOT NULL, active_ship_id TEXT REFERENCES ships(ship_id), generation INTEGER NOT NULL, maintenance INTEGER NOT NULL, created_at TEXT NOT NULL)",
                "CREATE TABLE IF NOT EXISTS accounts (account_id TEXT PRIMARY KEY, username TEXT NOT NULL, kind TEXT NOT NULL CHECK(kind IN ('company','operational','orphan')), retired INTEGER NOT NULL DEFAULT 0, registered_at TEXT NOT NULL)",
                "CREATE UNIQUE INDEX IF NOT EXISTS current_account_name ON accounts(username) WHERE retired=0",
                "CREATE TABLE IF NOT EXISTS memberships (account_id TEXT REFERENCES accounts(account_id), ship_id TEXT REFERENCES ships(ship_id), role TEXT NOT NULL, permissions TEXT NOT NULL, revision INTEGER NOT NULL DEFAULT 1, active INTEGER NOT NULL DEFAULT 1, PRIMARY KEY(account_id,ship_id))",
                "CREATE TABLE IF NOT EXISTS operations (operation_id TEXT PRIMARY KEY, kind TEXT NOT NULL, request_key TEXT NOT NULL, ship_id TEXT REFERENCES ships(ship_id), state TEXT NOT NULL, step TEXT NOT NULL, started_at TEXT NOT NULL, updated_at TEXT NOT NULL, error TEXT, recovery_status TEXT NOT NULL DEFAULT 'none', payload TEXT NOT NULL, UNIQUE(kind,request_key))",
                "CREATE TABLE IF NOT EXISTS published_versions (version_id TEXT PRIMARY KEY, created_at TEXT NOT NULL, manifest_sha256 TEXT NOT NULL, status TEXT NOT NULL)",
                "CREATE TABLE IF NOT EXISTS platform_values (key TEXT PRIMARY KEY, value TEXT NOT NULL)"
            ]
            for statement in statements:
                db.execute(statement)
            db.execute("INSERT OR IGNORE INTO installation VALUES(1,?,'legacy',NULL,0,0,?)", (identity['installation_id'], now()))
            if db.execute('SELECT installation_id FROM installation WHERE singleton=1').fetchone()[0] != identity['installation_id']:
                raise MetadataError('Metadata and persistent root identity do not match')
            db.execute("PRAGMA user_version=" + str(SCHEMA_VERSION))

    @contextmanager
    def connection(self):
        from storage_resolver import checked
        checked(self.path, self.root)
        if not self.exists():
            raise MetadataError("Platform metadata has not been initialized")
        db = sqlite3.connect(self.path, timeout=10)
        db.row_factory = sqlite3.Row
        try:
            db.execute("PRAGMA foreign_keys=ON")
            db.execute("PRAGMA busy_timeout=10000")
            if db.execute("PRAGMA user_version").fetchone()[0] != SCHEMA_VERSION:
                raise MetadataError("Unsupported metadata schema")
            yield db
        finally:
            db.close()

    @contextmanager
    def transaction(self):
        from storage_resolver import checked
        checked(self.path, self.root, writing=True)
        db = sqlite3.connect(self.path, timeout=10)
        db.row_factory = sqlite3.Row
        try:
            db.execute("PRAGMA foreign_keys=ON")
            db.execute("PRAGMA busy_timeout=10000")
            db.execute("PRAGMA synchronous=FULL")
            db.execute("BEGIN IMMEDIATE")
            yield db
            db.commit()
        except BaseException:
            db.rollback()
            raise
        finally:
            db.close()

    def state(self):
        if not self.exists():
            return {"mode": "legacy", "active_ship_id": None, "generation": 0, "maintenance": 0, "installation_id": None}
        with self.connection() as db:
            row = db.execute("SELECT * FROM installation WHERE singleton=1").fetchone()
            if row is None:
                raise MetadataError("Installation metadata is missing")
            return dict(row)

    def operations(self):
        with self.connection() as db:
            return [self.decode_operation(row) for row in db.execute("SELECT * FROM operations ORDER BY started_at DESC")]

    @staticmethod
    def decode_operation(row):
        result = dict(row)
        result["payload"] = json.loads(result["payload"])
        return result

    def operation(self, operation_id):
        with self.connection() as db:
            row = db.execute("SELECT * FROM operations WHERE operation_id=?", (operation_id,)).fetchone()
            if row is None:
                raise ValueError("Operation not found")
            return self.decode_operation(row)

    def update_operation(self, operation_id, *, state=None, step=None, payload=None, error=None, recovery_status=None):
        with self.transaction() as db:
            current = db.execute("SELECT * FROM operations WHERE operation_id=?", (operation_id,)).fetchone()
            if not current:
                raise ValueError("Operation not found")
            db.execute("UPDATE operations SET state=?,step=?,payload=?,error=?,recovery_status=?,updated_at=? WHERE operation_id=?",
                       (state or current["state"], step or current["step"],
                        json.dumps(payload if payload is not None else json.loads(current["payload"]), sort_keys=True),
                        error, recovery_status or current["recovery_status"], now(), operation_id))

    def set_maintenance(self, value):
        with self.transaction() as db:
            db.execute("UPDATE installation SET maintenance=? WHERE singleton=1", (int(value),))

    def account(self, username):
        if not self.exists():
            return None
        with self.connection() as db:
            row = db.execute("SELECT * FROM accounts WHERE username=? AND retired=0", (username,)).fetchone()
            return dict(row) if row else None

    def membership(self, username, ship_id):
        if not self.exists():
            return None
        with self.connection() as db:
            row = db.execute("SELECT a.account_id,m.* FROM accounts a JOIN memberships m USING(account_id) WHERE a.username=? AND a.retired=0 AND m.ship_id=? AND m.active=1",
                             (username, ship_id)).fetchone()
            return dict(row) if row else None

    def logical_snapshot(self):
        with self.connection() as db:
            names=['ships','accounts','memberships','installation']
            if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='import_packages'").fetchone():names.append('import_packages')
            snapshot={name: [dict(row) for row in db.execute('SELECT * FROM '+name)] for name in names}
            current=snapshot['installation'][0]
            snapshot['pending_import_operations']=[]
            if 'import_packages' in snapshot and current['mode']=='managed' and current['active_ship_id']:
                rows=db.execute("""SELECT o.* FROM operations o JOIN import_packages p ON p.operation_id=o.operation_id
                  WHERE o.kind='import_publication' AND o.ship_id=? AND p.local_ship_id=o.ship_id
                  AND o.state IN ('import_validating','import_copying','import_publishing')
                  AND p.status IN ('validating','publishing')""",(current['active_ship_id'],))
                snapshot['pending_import_operations']=[dict(row) for row in rows if json.loads(row['payload'])['generation']==current['generation']]
            return snapshot

    def restore_logical(self, snapshot, operation_id=None, payload=None, registration_id=None, operations=None):
        # Keep operation/audit history and immutable default versions. Never replace the DB with an older copy.
        restored_imports=[]
        if 'pending_import_operations' not in snapshot and any(row['status'] in ('validating','publishing') for row in snapshot.get('import_packages',[])):
            raise MetadataError('Recovery snapshot lacks pending import journals; preserve the verified backup for explicit recovery')
        if snapshot.get('pending_import_operations'):
            if not operation_id or not payload or not payload.get('rollback'):
                raise MetadataError('Pending import restoration requires verified lifecycle rollback')
            from import_store import verify_rollback_operations
            restored_imports=verify_rollback_operations(snapshot)
        with self.transaction() as db:
            generation = db.execute("SELECT generation FROM installation WHERE singleton=1").fetchone()[0] + 1
            db.execute("DELETE FROM memberships")
            db.execute("DELETE FROM installation")
            db.execute("UPDATE ships SET status='rolled_back'")
            db.execute("UPDATE accounts SET retired=1 WHERE kind!='company'")
            if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='import_packages'").fetchone():
                db.execute("UPDATE import_packages SET status='quarantined'")
            # Operations reference historical ships; their IDs must remain journaled.
            for table in ("ships", "accounts", "memberships", "installation"):
                for row in snapshot[table]:
                    row = dict(row)
                    if table == "installation":
                        row["generation"], row["maintenance"] = generation, 1
                    names = list(row)
                    conflict = " ON CONFLICT(" + ("ship_id" if table == "ships" else "account_id") + ") DO UPDATE SET " + ",".join(name + "=excluded." + name for name in names) if table in ("ships", "accounts") else ""
                    db.execute("INSERT INTO " + table + "(" + ",".join(names) + ") VALUES(" + ",".join("?" for _ in names) + ")" + conflict, list(row.values()))
            for row in snapshot.get('import_packages', []):
                names=list(row)
                db.execute('INSERT INTO import_packages('+','.join(names)+') VALUES('+','.join('?' for _ in names)+') ON CONFLICT(local_ship_id,package_id) DO UPDATE SET '+','.join(name+'=excluded.'+name for name in names),list(row.values()))
            for saved in restored_imports:
                restored_payload=json.loads(saved['payload'])
                restored_payload['generation']=generation
                db.execute("""UPDATE operations SET state=?,step=?,payload=?,error=NULL,
                  recovery_status='rollback_verified',updated_at=?
                  WHERE operation_id=? AND kind='import_publication' AND ship_id=?""",
                  (saved['state'],saved['step'],json.dumps(restored_payload),now(),saved['operation_id'],saved['ship_id']))
            if operation_id:
                from storage_resolver import bump_device_epoch
                bump_device_epoch(db)
                payload['rollback']['state'] = 'awaiting_restart'
                payload['rollback']['result_generation'] = generation
                if registration_id:
                    db.execute("UPDATE operations SET state='incomplete',step='awaiting_migration',recovery_status='retryable',updated_at=? WHERE operation_id=?", (now(), registration_id))
                # Operations a legacy clear abandoned return to where they were.
                for abandoned, previous in (operations or {}).items():
                    db.execute("UPDATE operations SET state=?,step=?,updated_at=? WHERE operation_id=?", (previous['state'], previous['step'], now(), abandoned))
                db.execute("UPDATE operations SET state='awaiting_restart',step='rollback_restored',payload=?,updated_at=?,recovery_status='rollback_verification' WHERE operation_id=?", (json.dumps(payload), now(), operation_id))

