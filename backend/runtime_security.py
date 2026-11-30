"""Phase 1 authentication boundary for HTTP operations and media.

Reuses opaque user sessions. Device credentials are independently revocable,
hashed at rest, and cannot reach account or reference administration.
"""
import hashlib
import json
import os
import secrets
import threading
import time
import uuid
from storage_resolver import path as storage_path
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field
from starlette.responses import JSONResponse

from file_safety import atomic_json, restrict_file

COOKIE = "navika_media_session"
DEVICES_FILE = storage_path('devices')
_lock = threading.RLock()
PUBLIC = {"/", "/login", "/health", "/server-time", "/reference/login-gallery",
          "/static/script.js", "/static/professional.css", "/openapi.json"}
PUBLIC_PREFIXES = ("/site-settings/", "/static/assets/", "/static/branding/",
                   "/static/subsystem-logos/", "/static/subsystem-models/",
                   "/static/subsystem-media/", "/screen-cast/")
DEVICE_PREFIXES = ("/visual/", "/visual-guides/", "/validation/", "/tts/")
DEVICE_PATHS = {"/logbook/acknowledge", "/ask", "/ask_audio", "/rag/query"}
LOCAL_VISUAL_PREFIXES = ("/visual/", "/visual-guides/", "/tts/")


def developer_local_request(request):
    """Direct loopback socket and literal local Host only; never trust proxy headers."""
    import ipaddress
    from urllib.parse import urlsplit
    try:
        if not request.client or not ipaddress.ip_address(request.client.host).is_loopback:
            return False
        if any(key.lower() in ('forwarded', 'x-real-ip') or key.lower().startswith('x-forwarded-')
               for key in request.headers):
            return False
        host = urlsplit('//'+request.headers.get('host', ''))
        if (host.hostname not in ('localhost', '127.0.0.1', '::1') or host.username is not None
                or host.password is not None or host.path or host.query or host.fragment):
            return False
        host.port  # Reject invalid/non-numeric ports as well.
        origin = request.headers.get('origin')
        return not origin or same_origin(origin, request.scope)
    except ValueError:
        return False


def local_visual_request(request):
    """Allow visual clients on the same machine without account/device tokens.

    NAVIKA's standalone server binds to loopback and Quest reaches it through
    adb reverse. Keep this exception limited to those routes and require a
    literal loopback socket/Host with no forwarding headers.
    """
    return (request.url.path.startswith(LOCAL_VISUAL_PREFIXES) and
            developer_local_request(request))


def local_visual_principal():
    """Stable, non-account identity for a loopback visual-only client."""
    return {"username": "local-visual-device", "role": "local_device", "permissions": []}


def _devices():
    if not DEVICES_FILE.exists():
        return {}
    data = json.loads(DEVICES_FILE.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or not isinstance(data.get("devices"), dict):
        raise ValueError("Device credentials require recovery")
    return data["devices"]


def _issuer_fingerprint(username):
    import auth
    company = auth._load_superadmin_credential()
    if company.get("username") == username and auth._is_hashed(company.get("password", "")):
        account = {**company, "role": "superadmin"}
    else:
        account = next((u for u in auth._load_users() if u.get("username") == username and u.get("role") in auth.ACCOUNT_ROLES), None)
    if account is None:
        raise ValueError("Pairing account is no longer active")
    # A credential/role change invalidates devices even if cleanup cannot persist.
    return hashlib.sha256(json.dumps(account, sort_keys=True).encode()).hexdigest()

def _device_scope(username):
    import auth
    import storage_resolver as storage
    current = storage.state()
    if current['mode'] == 'legacy':
        return {'authorization_epoch': storage.device_epoch()}
    if not current['active_ship_id']:
        raise ValueError('Register a local ship before connecting a headset')
    role = 'superadmin' if auth._is_superadmin_username(username) else next((u['role'] for u in auth._load_users() if u['username'] == username), 'user')
    identity = storage.identity(username, role)
    return {**identity, 'ship_id': current['active_ship_id'], 'authorization_epoch':storage.device_epoch()}


def issue_device(device_id, actor, hours=None):
    device_id = str(device_id).strip()
    if not device_id or len(device_id) > 128 or (hours is not None and (isinstance(hours, bool) or not isinstance(hours, int) or not 1 <= hours <= 720)):
        raise ValueError("Invalid device identity or lifetime")
    token = secrets.token_urlsafe(32)
    digest = hashlib.sha256(token.encode()).hexdigest()
    issuer = _issuer_fingerprint(actor)
    with _lock:
        data = _devices()
        # Re-pairing immediately revokes the previous credential for this device.
        data = {key: value for key, value in data.items() if value["device_id"] != device_id}
        data[digest] = {"device_id": device_id, "username": actor, "issuer_fingerprint": issuer,
                        **_device_scope(actor), "persistent": hours is None,
                        "expires_at": None if hours is None else time.time() + hours * 3600}
        atomic_json(DEVICES_FILE, {"devices": data}, private=True)
    return token, data[digest]["expires_at"]


def device_session(token):
    if not token:
        return None
    try:
        with _lock:
            item = _devices().get(hashlib.sha256(token.encode()).hexdigest())
        valid_lifetime = item and ((item.get("persistent") is True and item.get("expires_at") is None) or
                                  (not item.get("persistent") and item["expires_at"] > time.time()))
        if valid_lifetime and secrets.compare_digest(
                item.get("issuer_fingerprint", ""), _issuer_fingerprint(item["username"])):
            if any(item.get(key, 0 if key == 'authorization_epoch' else None) != value for key, value in _device_scope(item['username']).items()):
                return None
            return {**item, "role": "device", "permissions": [], "_token": token}
    except (OSError, ValueError, KeyError, TypeError):
        pass  # Fail closed; never repair credentials as a side effect of login.
    return None


def trust_existing_device(device_id, backup_dir):
    """Explicit local administration: retain an approved device's existing token.

    Never called by startup/login. Only the requested, currently valid enrollment
    changes; byte-exact private backup must succeed before the atomic write.
    """
    backup_dir = Path(backup_dir).resolve()
    if backup_dir.is_relative_to(Path(__file__).resolve().parent.parent):
        raise ValueError("Keep the credential backup outside the NAVIKA project")
    with _lock:
        original = DEVICES_FILE.read_bytes()
        data = _devices()
        matches = [value for value in data.values() if value.get("device_id") == device_id]
        if len(matches) != 1:
            raise ValueError("Exactly one existing enrollment for the requested device is required")
        item = matches[0]
        if not secrets.compare_digest(item.get("issuer_fingerprint", ""), _issuer_fingerprint(item["username"])):
            raise ValueError("The device enrollment is no longer approved")
        if item.get("persistent") is True and item.get("expires_at") is None:
            return None
        if not isinstance(item.get("expires_at"), (int, float)) or item["expires_at"] <= time.time():
            raise ValueError("Expired enrollment requires fresh NAVIKA sign-in approval")
        backup_dir.mkdir(parents=True, exist_ok=True)
        backup = backup_dir / ("device-trust-" + uuid.uuid4().hex + ".json")
        backup.touch(exist_ok=False)
        restrict_file(backup)
        backup.write_bytes(original)
        if hashlib.sha256(backup.read_bytes()).digest() != hashlib.sha256(original).digest():
            raise OSError("Credential backup verification failed; trust was not changed")
        item["persistent"] = True
        item["expires_at"] = None
        atomic_json(DEVICES_FILE, {"devices": data}, private=True)
        return backup


def revoke_device(device_id):
    with _lock:
        data = _devices()
        atomic_json(DEVICES_FILE, {"devices": {k: v for k, v in data.items()
                                              if v["device_id"] != device_id}}, private=True)


def revoke_for_user(username):
    with _lock:
        if not DEVICES_FILE.exists():
            return
        data = _devices()
        remaining = {k: v for k, v in data.items() if v["username"] != username}
        if remaining != data:
            atomic_json(DEVICES_FILE, {"devices": remaining}, private=True)


def same_origin(origin, scope):
    headers = dict(scope["headers"])
    host = headers.get(b"host", b"").decode()
    return origin == scope.get("scheme", "http") + "://" + host


IDENTITY_PARAMETERS = {"device_id", "session_id", "visual_session_id", "visual_guide_session_id",
                       "validation_session_id", "username", "started_by"}


def _owned_session(kind, identity, principal):
    if kind in {"session_id", "visual_session_id"}:
        import visual_transport
        owner = visual_transport._load()["sessions"].get(identity)
    elif kind == "visual_guide_session_id":
        import visual_guide_service
        owner = visual_guide_service.get_session(identity)
    else:
        import validation_service
        owner = validation_service.get_session(identity)
    if owner is None:
        raise HTTPException(404, "Device session not found")
    if owner.get("device_id") != principal["device_id"]:
        raise HTTPException(403, "Device session access denied")


def _authorize_values(values, principal):
    if "device_id" in values:
        if not values["device_id"]:
            raise HTTPException(422, "Device identity is required")
        if values["device_id"] != principal["device_id"]:
            raise HTTPException(403, "Device identity mismatch")
    for key in ("session_id", "visual_session_id", "visual_guide_session_id", "validation_session_id"):
        if values.get(key):
            _owned_session(key, values[key], principal)


def authorize_request(request: Request):
    """Authorize resolved route/query identities; never interpret raw JSON bytes."""
    path = request.url.path
    if path in PUBLIC or path.startswith(PUBLIC_PREFIXES):
        return None
    import sessions
    authorization = request.headers.get("authorization", "")
    principal = sessions.get_session(authorization[7:].strip()) if authorization.startswith("Bearer ") else None
    local_visual = local_visual_request(request)
    # Local visual clients are self-connecting. A device token is optional and
    # cannot make the device identity stale when an APK/Editor ID changes.
    if local_visual and (not principal or principal.get("role") == "device"):
        principal = local_visual_principal()
    if not principal:
        raise HTTPException(401, _unauthorized_detail(path))
    for key in IDENTITY_PARAMETERS | set(request.path_params):
        if len(request.query_params.getlist(key)) > 1:
            raise HTTPException(422, "Duplicate identity parameter: " + key)
    if principal.get("role") == "device" and not local_visual:
        if not (path in DEVICE_PATHS or path.startswith(DEVICE_PREFIXES)) or path == "/visual/sessions":
            raise HTTPException(403, "Device credential is not authorized for this operation")
        _authorize_values(dict(request.query_params), principal)
        _authorize_values(request.path_params, principal)
    return principal


def _unauthorized_detail(path):
    """Name the required credential correctly for Unity/Quest visual routes."""
    if path.startswith("/visual/") or path.startswith("/visual-guides/"):
        return "Device authorization is missing or invalid; pair this Unity or Quest device again"
    return "Session expired or invalid; please log in again"


def device_request(model):
    """FastAPI validates the model first, including every supported JSON media type."""
    def validated(request: Request, req: model):
        principal = authorize_request(request)
        if principal and principal.get("role") == "device":
            _authorize_values(req.model_dump(), principal)
        if principal and principal.get("role") in {"device", "local_device"}:
            actor_name = principal["username"]
            for actor in ("username", "started_by"):
                if hasattr(req, actor):
                    setattr(req, actor, actor_name)
        return req
    return validated


async def authorize_device_form(request: Request):
    principal = authorize_request(request)
    if principal and principal.get("role") == "device":
        form = await request.form()
        for key in IDENTITY_PARAMETERS:
            if len(form.getlist(key)) > 1:
                raise HTTPException(422, "Duplicate identity parameter: " + key)
        values = {key: form[key] for key in IDENTITY_PARAMETERS if form.get(key)}
        _authorize_values(values, principal)


class RuntimeSecurity:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        import sessions
        from http.cookies import SimpleCookie
        headers = dict(scope["headers"])
        path, method = scope["path"], scope["method"]
        origin = headers.get(b"origin", b"").decode()
        unsafe = method not in {"GET", "HEAD", "OPTIONS"}
        if origin and unsafe and not same_origin(origin, scope):
            return await JSONResponse({"detail": "Cross-origin mutation denied"}, 403)(scope, receive, send)
        public = path in PUBLIC or path.startswith(PUBLIC_PREFIXES)
        authorization = headers.get(b"authorization", b"").decode()
        token = authorization[7:].strip() if authorization.startswith("Bearer ") else ""
        from_cookie = False
        if not authorization:
            cookie = SimpleCookie()
            try:
                cookie.load(headers.get(b"cookie", b"").decode())
                token = cookie[COOKIE].value if COOKIE in cookie else ""
            except Exception:
                token = ""
            from_cookie = bool(token)
        principal = sessions.get_session(token) if token else None
        if not public:
            local_visual = local_visual_request(Request(scope))
            if not principal and not local_visual:
                response = JSONResponse({"detail": _unauthorized_detail(path)}, 401)
                if path == "/logout":
                    response.delete_cookie(COOKIE)
                return await response(scope, receive, send)
            if from_cookie and unsafe and not same_origin(origin, scope):
                return await JSONResponse({"detail": "Same-origin request required"}, 403)(scope, receive, send)
            if principal and principal.get("role") == "device" and not local_visual and not (path in DEVICE_PATHS or path.startswith(DEVICE_PREFIXES)):
                return await JSONResponse({"detail": "Device credential is not authorized for this operation"}, 403)(scope, receive, send)
        if from_cookie and principal:
            scope = dict(scope)
            scope["headers"] = list(scope["headers"]) + [(b"authorization", ("Bearer " + token).encode())]
        if path.startswith("/static/") and not public:
            if any(part.startswith(".") for part in path.split("/") if part):
                return await JSONResponse({"detail": "Not found"}, 404)(scope, receive, send)
            if path.startswith("/static/uploaded_documents/"):
                import documents
                try:
                    present = any(item.get("url") == path for item in documents.list_documents())
                except (OSError, ValueError):
                    return await JSONResponse({"detail": "Document registry requires recovery"}, 503)(scope, receive, send)
                if not present:
                    return await JSONResponse({"detail": "Not found"}, 404)(scope, receive, send)
        limit = int(os.environ.get("NAVIKA_MAX_UPLOAD_BYTES", str(512 * 1024 * 1024)))
        try:
            length = int(headers.get(b"content-length", b"0"))
        except ValueError:
            return await JSONResponse({"detail": "Invalid content length"}, 400)(scope, receive, send)
        if unsafe and length > limit:
            return await JSONResponse({"detail": "Upload exceeds configured limit"}, 413)(scope, receive, send)
        received = 0

        async def bounded_receive():
            nonlocal received
            message = await receive()
            received += len(message.get("body", b""))
            if received > limit:
                raise HTTPException(413, "Upload exceeds configured limit")
            return message

        async def private_send(message):
            if message["type"] == "http.response.start" and not public:
                message = dict(message)
                message["headers"] = [(k, v) for k, v in message.get("headers", [])
                                      if k.lower() != b"cache-control"] + [
                                          (b"cache-control", b"private, no-store"),
                                          (b"x-content-type-options", b"nosniff")]
            await send(message)

        await self.app(scope, bounded_receive, private_send)


def create_router(require_admin, require_signed_in):
    router = APIRouter(prefix="/security")

    class PairRequest(BaseModel):
        device_id: str = Field(min_length=1, max_length=128)
        hours: int | None = Field(default=None, ge=1, le=720)

    @router.post("/devices")
    def pair(req: PairRequest, session=Depends(require_signed_in)):
        import audit_log
        if session.get("role") not in {"user", "admin", "ship_superadmin", "superadmin"}:
            raise HTTPException(403, "Sign in to NAVIKA to connect a headset")
        token, expiry = issue_device(req.device_id, session["username"], req.hours)
        audit_log.append(session["username"], "device.paired", req.device_id)
        return {"token": token, "expires_at": expiry, "persistent": req.hours is None, "device_id": req.device_id}

    @router.delete("/devices/{device_id}")
    def revoke(device_id: str, session=Depends(require_signed_in)):
        import audit_log
        with _lock:
            if session.get("role") == "user":
                if any(
                    item.get("username") != session["username"]
                    for item in _devices().values() if item.get("device_id") == device_id
                ):
                    raise HTTPException(403, "Cannot revoke another account's device enrollment")
            else:
                require_admin(session)
            revoke_device(device_id)
        audit_log.append(session["username"], "device.revoked", device_id)
        return {"success": True}

    @router.get("/cast-authorize")
    def cast_authorize(request: Request):
        # Middleware already verified the user session; device tokens cannot reach this route.
        return {"success": True}

    return router
