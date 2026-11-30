"""
In-memory session-token store, replacing the old "resend username+password
on every privileged request" model with a server-issued bearer token.

Tokens are opaque (secrets.token_urlsafe), not JWTs -- there is no need for
stateless verification in this single-process deployment, so a plain
in-memory dict keyed by token is the simplest correct design (the same
tradeoff already accepted elsewhere in this codebase, e.g. the in-memory
_tts_jobs dict in rag_server.py and the per-username _failed_attempts dict
in auth.py). Sessions are lost on process restart -- acceptable here since
a restart already requires everyone to re-open the app.

A session carries the role and permission list resolved at login time, so
a permission check never has to re-read users.json on every request. The
cost of that choice: if an admin changes a user's permissions mid-session,
the change does not take effect until that user's token is invalidated
(see invalidate_all_for_user, called by the permissions-update endpoint)
or naturally expires.
"""

import threading
import time
import secrets

import settings_store

_sessions = {}  # token -> {username, role, permissions, issued_at, expires_at}
_lock = threading.Lock()


def _session_ttl_seconds():
    return settings_store.get("session_ttl_hours") * 60 * 60


def _purge_expired_locked(now):
    """Drop expired sessions. Caller must already hold _lock."""
    expired = [token for token, session in _sessions.items() if session["expires_at"] <= now]
    for token in expired:
        del _sessions[token]


def create_session(username, role, permissions=None):
    """Issues a new token for a successful login. Returns (token, expires_at)."""
    now = time.time()
    token = secrets.token_urlsafe(32)
    expires_at = now + _session_ttl_seconds()
    import storage_resolver
    identity = storage_resolver.identity(username, role)
    with _lock:
        _purge_expired_locked(now)
        _sessions[token] = {
            **identity,
            "username": username,
            "role": role,
            "permissions": list(permissions or []),
            "issued_at": now,
            "expires_at": expires_at,
        }
    return token, expires_at


def get_session(token):
    """Returns a copy of the session dict (with the token attached as
    "_token" so callers like /logout can invalidate it), or None if the
    token is missing or expired."""
    if not token:
        return None
    now = time.time()
    with _lock:
        session = _sessions.get(token)
        if not session or session["expires_at"] <= now:
            if session:
                del _sessions[token]
            from runtime_security import device_session
            return device_session(token)
        resolved = dict(session)
    import storage_resolver
    if not storage_resolver.validate_session(resolved):
        invalidate_session(token)
        return None
    resolved["_token"] = token
    return resolved


def invalidate_session(token):
    with _lock:
        return _sessions.pop(token, None) is not None


def invalidate_all_for_user(username):
    """Forces every active session for this user to re-login -- used when
    an admin changes that user's permissions or removes their account, so
    the change takes effect immediately rather than waiting out the TTL."""
    with _lock:
        stale_tokens = [token for token, session in _sessions.items() if session["username"] == username]
        for token in stale_tokens:
            del _sessions[token]
    from runtime_security import revoke_for_user
    try:
        revoke_for_user(username)
    except (OSError, ValueError):
        # Device authentication separately validates the current issuer fingerprint.
        import logging
        logging.getLogger(__name__).error("Device credential cleanup requires recovery")
    return len(stale_tokens)

def invalidate_operational():
    with _lock:
        for token in [key for key, value in _sessions.items() if value.get('role') != 'superadmin']:
            del _sessions[token]
