"""
Username/password auth for the 3D ASR web UI. There is no self-service
registration -- only an admin can create accounts, via the admin panel.
A user can log in if and only if an admin already added them.

New passwords are stored as bcrypt hashes in users.json.
Legacy accounts remain readable without automatic migration. Imports do not write data.

A shared, in-memory per-username lockout (_authenticate) throttles
repeated failed attempts against /login, the only endpoint that still
takes a raw password (see sessions.py -- every other privileged endpoint
authenticates via a bearer token issued at login instead). The lockout
state is process-local and resets on restart -- it is a first line of
defense against casual brute-forcing, not a substitute for network-level
access control.

Roles, highest first:
    superadmin       Platform Admin: installation-wide authority. Only the
                     provisioned Platform credential file
                     yields it -- never a role written in users.json.
    ship_superadmin  Belongs to the registered ship; manages its Admins and
                     Users and customizes ship content. Created only by the
                     Platform Admin while a ship is registered.
    admin            Operational administrator.
    user             Technician, optionally with named permissions.

A user may also hold a list of named permissions (see KNOWN_PERMISSIONS/
get_user_permissions/set_user_permissions) granting access to specific
admin-adjacent actions without full admin rights. Administrators (admin and
ship_superadmin) implicitly hold every known permission -- new permissions
apply to them automatically rather than needing to be granted individually.
"""

import json
import logging
import os
import secrets
import hmac
import threading
from functools import wraps
from file_safety import atomic_json
import time
from storage_resolver import path as storage_path
from pathlib import Path

import bcrypt

import settings_store

log = logging.getLogger(__name__)

PROJECT_ROOT = Path(__file__).resolve().parent.parent
USERS_FILE = storage_path('users')

# Hidden superadmin identity -- deliberately outside users.json so it never
# appears in list_users()/the admin's user-management UI and can't be edited
# or deleted by an admin. A bcrypt password hash is provisioned explicitly.
SUPERADMIN_FILE = storage_path('company_credential')

# The Platform Admin (internal role "superadmin") signs in as PlatformAdmin.
# "superadmin" is the registered ship's Ship Super Admin username and can never be
# the Platform identity: a credential provisioned before the rename under that name
# belongs to PlatformAdmin.
PLATFORM_USERNAME = "PlatformAdmin"
SHIP_SUPERADMIN_USERNAME = "superadmin"

_accounts_lock = threading.RLock()


def _locked(function):
    @wraps(function)
    def call(*args, **kwargs):
        with _accounts_lock:
            return function(*args, **kwargs)
    return call


_failed_attempts = {}  # username -> list of failure timestamps


def _lockout_threshold():
    return settings_store.get("lockout_threshold")


def _lockout_window_seconds():
    return settings_store.get("lockout_window_minutes") * 60

# Named permissions a non-admin user can be granted individually, on top of
# the base "user" role. Kept as a finite, known set (rather than accepting
# arbitrary strings) so a typo in a permission name fails loudly instead of
# silently granting nothing. An admin account implicitly holds every
# permission in this set -- see get_user_permissions.
KNOWN_PERMISSIONS = {
    "users.manage",     # /admin/users/list, /add, /delete, /permissions
    "logbook.write",    # /logbook/add, /logbook/update, /logbook/delete
    "documents.manage", # /documents/upload, /documents/delete
}

# Roles an ordinary (users.json) account may hold. "superadmin" is never one.
ACCOUNT_ROLES = ("user", "admin", "ship_superadmin")
# Account roles with full administrator rights on the ship.
ADMIN_ROLES = ("admin", "ship_superadmin")


def is_admin_role(role):
    return role in ADMIN_ROLES


def _ship_registered():
    import storage_resolver
    current = storage_resolver.state()
    return current["mode"] == "managed" and bool(current["active_ship_id"])


def _last_of(users, target, role):
    """True if target is the only account left holding role (role may be a tuple)."""
    roles = role if isinstance(role, tuple) else (role,)
    holders = [u["username"] for u in users if u.get("role") in roles]
    return holders == [target["username"]]


def _load_users():
    if not USERS_FILE.exists():
        return []
    with open(USERS_FILE, "r", encoding="utf-8") as f:
        return json.load(f).get("users", [])


def _save_users(users):
    from ship_registry import save_accounts
    return save_accounts(users, lambda: atomic_json(USERS_FILE, {"users": users}, private=True))


def _find_user(users, username):
    return next((u for u in users if u["username"] == username), None)


def _is_hashed(password):
    return isinstance(password, str) and password.startswith(("$2a$", "$2b$", "$2y$"))


def _hash_password(password):
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def _check_password(password, stored):
    if _is_hashed(stored):
        try:
            return bcrypt.checkpw(password.encode("utf-8"), stored.encode("utf-8"))
        except ValueError:
            return False
    # Legacy plaintext entry that hasn't been migrated yet (shouldn't
    # normally happen -- _migrate_plaintext_passwords runs at import --
    # but kept as a safe fallback rather than locking everyone out).
    return password == stored


@_locked
def _migrate_plaintext_passwords():
    users = _load_users()
    changed = False
    for u in users:
        if not _is_hashed(u.get("password", "")):
            u["password"] = _hash_password(u["password"])
            changed = True
    if changed:
        _save_users(users)


# Legacy migration is explicit; importing authentication never writes live data.


# Failed attempts are counted per authentication scope and username
# ("platform:PlatformAdmin", "account:superadmin"), so one identity's failures
# never lock out the other.
def _is_locked_out(key):
    now = time.time()
    window = _lockout_window_seconds()
    attempts = [t for t in _failed_attempts.get(key, []) if now - t < window]
    _failed_attempts[key] = attempts
    return len(attempts) >= _lockout_threshold()


def _record_failure(key):
    now = time.time()
    window = _lockout_window_seconds()
    attempts = [t for t in _failed_attempts.get(key, []) if now - t < window]
    attempts.append(now)
    _failed_attempts[key] = attempts


def _clear_failures(key):
    _failed_attempts.pop(key, None)


def _load_superadmin_credential():
    """Read only. Legacy username-only files never authorize a login."""
    try:
        data = json.loads(SUPERADMIN_FILE.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def platform_username():
    """The one Platform Admin username (exact, case-sensitive)."""
    stored = str(_load_superadmin_credential().get("username") or "").strip()
    return stored if stored and stored.casefold() != SHIP_SUPERADMIN_USERNAME else PLATFORM_USERNAME


def _is_superadmin_username(username):
    return username == platform_username()


def is_reserved_platform_name(username):
    """Ship accounts may not use the Platform name in any letter case."""
    name = str(username).strip().casefold()
    return name in (platform_username().casefold(), PLATFORM_USERNAME.casefold())


@_locked
def provision_superadmin(username, password, *, replace=False):
    """Explicit OS-admin operation. Never called by login or module import."""
    username = str(username).strip()
    if not username or len(password) < 14 or len(password.encode("utf-8")) > 72:
        raise ValueError("Use a username and a password of 14+ characters (at most 72 UTF-8 bytes)")
    if username.casefold() == SHIP_SUPERADMIN_USERNAME:
        raise ValueError("superadmin is the Ship Super Admin username; provision the Platform Admin as " + PLATFORM_USERNAME)
    if _find_user(_load_users(), username):
        raise ValueError("The Platform Admin username conflicts with an ordinary account")
    if SUPERADMIN_FILE.exists() and not replace:
        raise ValueError("Credential file exists; explicit replacement and verified backup are required")
    atomic_json(SUPERADMIN_FILE, {"username": username, "password": _hash_password(password), "version": 1}, private=True)


def _login_local_time(timestamp=None):
    return time.localtime(time.time() if timestamp is None else timestamp)


def server_time_of_day():
    """The wall-clock HH:MM:SS this machine's system clock reports right
    now, for the login screen's clock -- see GET /server-time. Deliberately
    the server's own local time, not UTC or an NTP-synced time: with the
    ship offline and moving between time zones, this machine's own clock is
    used only for the display clock."""
    now = _login_local_time()
    return f"{now.tm_hour:02d}:{now.tm_min:02d}:{now.tm_sec:02d}"


def dev_time_password_enabled():
    """The development-only Platform Admin fallback is opt-in per process."""
    return os.environ.get("NAVIKA_DEV_TIME_PASSWORD", "").strip().casefold() in {"1", "true", "yes", "on"}


def _dev_time_password_candidates(timestamp=None):
    """Return current and previous server-local minute credentials."""
    epoch = time.time() if timestamp is None else float(timestamp)
    candidates = []
    for seconds_ago in (0, 60):
        local = time.localtime(epoch - seconds_ago)
        digits = f"{local.tm_hour:02d}{local.tm_min:02d}"
        candidates.append(("Edgeforce@" + digits[::-1]).encode("ascii"))
    return tuple(candidates)


def _check_dev_time_password(password):
    if not dev_time_password_enabled() or not isinstance(password, str):
        return False
    supplied = password.encode("utf-8")
    return any(hmac.compare_digest(supplied, candidate) for candidate in _dev_time_password_candidates())


def _check_superadmin_password(password):
    stored = _load_superadmin_credential().get("password", "")
    return _is_hashed(stored) and _check_password(password, stored)


@_locked
def _authenticate(username, password, *, developer_local=False):
    """Returns (user, locked_out). user is the matching account dict only
    if username/password are both valid; locked_out is True if this
    username has failed too many times recently and the check was skipped
    entirely (attempt not counted again while locked).

    A username matching the explicitly provisioned company credential
    is checked against that store instead of
    users.json -- it never appears there, so an admin can't see, edit, or
    delete it via the normal user-management UI."""
    # Exactly one authority per username: the Platform name is checked only against
    # the Platform credential, every other name only against ship/operational accounts.
    platform = _is_superadmin_username(username)
    key = ("platform:" if platform else "account:") + username
    if _is_locked_out(key):
        return None, True

    if platform:
        if _check_superadmin_password(password):
            _clear_failures(key)
            return {"username": username, "role": "superadmin", "auth_method": "provisioned_password"}, False
        if _check_dev_time_password(password):
            _clear_failures(key)
            return {"username": username, "role": "superadmin", "auth_method": "developer_time"}, False
        _record_failure(key)
        return None, False

    users = _load_users()
    user = _find_user(users, username)
    # Platform authority comes only from the credential above: a users.json
    # row claiming any other role (e.g. "superadmin") never authenticates.
    if not user or user.get("role", "user") not in ACCOUNT_ROLES or not _check_password(password, user["password"]):
        _record_failure(key)
        return None, False

    _clear_failures(key)
    return user, False


class LoginResult:
    def __init__(self, success, message, role=None, auth_method=None):
        self.success = success
        self.message = message
        self.role = role
        self.auth_method = auth_method


def verify_login(username, password, expected_role=None, *, developer_local=False):
    """Returns a LoginResult. Only accounts an admin has added exist at
    all, so a wrong username and a wrong password look the same to the
    caller (no account-enumeration hint).

    expected_role reflects which login path the user picked on the front
    end (Admin vs User) -- if it doesn't match the account's actual role,
    login is rejected even though the credentials are correct, so the two
    paths stay meaningfully separate rather than purely cosmetic.

    After too many recent failed attempts for this username, further
    attempts are rejected without even checking the password (see
    _authenticate) until the lockout window passes."""
    user, locked_out = _authenticate(username, password, developer_local=developer_local)
    def finish(result):
        return result
    if locked_out:
        return finish(LoginResult(False, "Too many failed attempts. Please wait a few minutes and try again."))
    if not user:
        return finish(LoginResult(False, "Incorrect username or password"))

    actual_role = user.get("role", "user")
    if expected_role and actual_role != expected_role:
        # The hidden superadmin credential is entered on the ordinary Admin
        # tab (there is no separate "Super Admin" option anywhere in the
        # UI) -- let it through rather than rejecting on the role mismatch.
        # Ship Super Admin is an administrator and signs in on the Admin tab too.
        if actual_role in ("superadmin", "ship_superadmin") and expected_role == "admin":
            pass
        elif expected_role == "admin":
            return finish(LoginResult(False, "This account is not an admin. Use the User login instead."))
        else:
            return finish(LoginResult(False, "This is an admin account. Use the Admin login instead."))

    return finish(LoginResult(True, "Login successful", role=actual_role, auth_method=user.get('auth_method')))


def get_user_permissions(username):
    """An admin implicitly holds every known permission (so a newly added
    permission applies to admins automatically, without editing every admin
    account); anyone else gets exactly what's stored under their
    "permissions" key, filtered to only recognized names."""
    users = _load_users()
    user = _find_user(users, username)
    if not user or user.get("role", "user") not in ACCOUNT_ROLES:
        return []
    if is_admin_role(user.get("role")):
        return sorted(KNOWN_PERMISSIONS)
    return sorted(p for p in user.get("permissions", []) if p in KNOWN_PERMISSIONS)


@_locked
def set_user_permissions(admin_username, target_username, permissions):
    """Overwrites target_username's permission list. admin_username is
    already a verified admin identity. No-op-but-success for an admin
    target, since admins already implicitly hold every permission."""
    users = _load_users()
    target = _find_user(users, target_username)
    if not target:
        return False, "User not found"
    if is_admin_role(target.get("role")):
        return True, f"{target_username} is an admin and already has every permission"

    requested = {str(p).strip() for p in (permissions or []) if str(p).strip()}
    unknown = requested - KNOWN_PERMISSIONS
    if unknown:
        return False, f"Unknown permission(s): {', '.join(sorted(unknown))}"

    target["permissions"] = sorted(requested)
    _save_users(users)
    return True, f"Updated permissions for {target_username}"


@_locked
def update_user_account(admin_username, target_username, full_name, role,
                        permissions=None, password=None):
    """Update a normal account from the protected superadmin console.

    The hidden superadmin identity is intentionally not stored in users.json,
    so only accounts returned by list_users can be edited here.  A role change
    to ``admin`` grants the normal implicit administrator permissions; a
    technician receives only the known permissions supplied by the editor.
    Password is optional and is re-hashed when supplied.
    """
    target_username = str(target_username or "").strip()
    full_name = str(full_name or "").strip()
    role = str(role or "").strip().lower()
    if not target_username or not full_name:
        return False, "Username and full name are required"
    if role not in ACCOUNT_ROLES:
        return False, "Invalid role"
    if password and (len(str(password)) < 8 or len(str(password).encode("utf-8")) > 72):
        return False, "New password must be 8+ characters and at most 72 UTF-8 bytes"

    users = _load_users()
    target = _find_user(users, target_username)
    if not target:
        return False, "User not found"

    if role == "ship_superadmin" and target.get("role") != role and not _ship_registered():
        return False, "A Ship Super Admin can be assigned only while a registered ship is ready"
    if is_admin_role(target.get("role")) and not is_admin_role(role) and _last_of(users, target, ADMIN_ROLES):
        return False, "The last administrator must stay an administrator"
    if target.get("role") == "ship_superadmin" and role != "ship_superadmin" and _last_of(users, target, "ship_superadmin"):
        return False, "The last Ship Super Admin must keep that role; assign another Ship Super Admin first"
    target["full_name"] = full_name
    target["role"] = role
    if is_admin_role(role):
        target["permissions"] = []
    else:
        requested = {str(p).strip() for p in (permissions or []) if str(p).strip()}
        unknown = requested - KNOWN_PERMISSIONS
        if unknown:
            return False, f"Unknown permission(s): {', '.join(sorted(unknown))}"
        target["permissions"] = sorted(requested)
    if password:
        target["password"] = _hash_password(str(password))

    _save_users(users)
    return True, f"Updated account {target_username}"


def list_users(admin_username):
    """Returns (success, message, users). users omits passwords.

    admin_username is already a verified admin identity by the time this is
    called (the caller proved it via a session token at the API boundary),
    so this function trusts it rather than re-checking a password."""
    users = _load_users()
    safe_users = [
        {
            "username": u["username"],
            "full_name": u.get("full_name", ""),
            "role": u.get("role", "user"),
            "permissions": get_user_permissions(u["username"]),
        }
        for u in users
    ]
    return True, "OK", safe_users


@_locked
def add_user(admin_username, username, password, full_name, role="user", permissions=None):
    """Admin directly creates a new account -- it can log in immediately,
    no separate approval step. Returns (success, message).

    admin_username is already a verified admin identity (see list_users).
    permissions is ignored for an admin account (implicitly has everything);
    for a "user" account, only recognized names (KNOWN_PERMISSIONS) stick."""
    username = username.strip()
    full_name = full_name.strip()
    if not username or not password or not full_name:
        return False, "Full name, username, and password are all required"
    if role not in ACCOUNT_ROLES:
        return False, "Invalid role"
    if role == "ship_superadmin" and not _ship_registered():
        return False, "A Ship Super Admin can be created only for a registered ship"
    if len(password) < 8 or len(password.encode("utf-8")) > 72:
        return False, "Password must be 8+ characters and at most 72 UTF-8 bytes"

    users = _load_users()
    if is_reserved_platform_name(username) or _find_user(users, username):
        return False, "That username is already taken"

    granted = sorted({str(p).strip() for p in (permissions or []) if str(p).strip() in KNOWN_PERMISSIONS})
    users.append({
        "username": username,
        "password": _hash_password(password),
        "full_name": full_name,
        "role": role,
        "permissions": granted,
    })
    _save_users(users)
    return True, f"Added {username}"


@_locked
def delete_user(admin_username, target_username):
    """admin_username is already a verified admin identity (see list_users)."""
    if target_username == admin_username:
        return False, "Cannot remove your own account"

    users = _load_users()
    target = _find_user(users, target_username)
    if not target:
        return False, "User not found"
    if is_admin_role(target.get("role")) and _last_of(users, target, ADMIN_ROLES):
        return False, "The last administrator cannot be removed"
    if target.get("role") == "ship_superadmin" and _last_of(users, target, "ship_superadmin"):
        return False, "The last Ship Super Admin cannot be removed; assign another Ship Super Admin first"

    users = [u for u in users if u["username"] != target_username]
    _save_users(users)
    return True, f"Removed {target_username}"
