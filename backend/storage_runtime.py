"""Request/background leases and restart barriers for filesystem lifecycle operations."""
import asyncio
import contextvars
import threading
import time
from contextlib import contextmanager
from functools import wraps
from starlette.responses import JSONResponse
from starlette.staticfiles import StaticFiles
import storage_resolver as storage
from platform_metadata import Repository

_condition = threading.Condition()
_readers = 0
_exclusive = False
_hooks = {}
_after_hooks = {}
_worker_handle = None
_operation_lock = threading.RLock()

def serialized(function):
    @wraps(function)
    def run(*args, **kwargs):
        with _operation_lock:
            return function(*args, **kwargs)
    return run

def register_hook(name, callback):
    _hooks[name] = callback

def register_after_hook(name, callback):
    _after_hooks[name] = callback

def claim_worker():
    """The existing in-memory sessions and lifecycle gates require one backend process."""
    global _worker_handle
    if _worker_handle is not None:
        return
    from file_safety import restrict_file
    root = storage.persistent_root()
    storage.ensure_root(root)
    restrict_file(root)
    file = storage.child(root, 'backend.lock', writing=True)
    handle = file.open('a+b')
    try:
        handle.seek(0, 2)
        if handle.tell() == 0:
            handle.write(b'0')
            handle.flush()
        handle.seek(0)
        if __import__('os').name == 'nt':
            __import__('msvcrt').locking(handle.fileno(), __import__('msvcrt').LK_NBLCK, 1)
        else:
            __import__('fcntl').flock(handle.fileno(), __import__('fcntl').LOCK_EX | __import__('fcntl').LOCK_NB)
    except OSError:
        handle.close()
        raise storage.StorageError('Another NAVIKA backend owns this persistent root; stop it before starting another worker') from None
    _worker_handle = handle  # OS releases the lock even after a crash.

def acquire(company=False):
    global _readers
    with _condition:
        current = storage.state() if company else storage.assert_epoch()
        if _exclusive or current["maintenance"]:
            raise storage.StorageError("NAVIKA is in maintenance mode")
        if not company and current["mode"] != "legacy" and not current["active_ship_id"]:
            raise storage.StorageError("No local ship is registered")
        _readers += 1
        return current["generation"]

def release():
    global _readers
    with _condition:
        _readers -= 1
        _condition.notify_all()

@contextmanager
def reader(expected=None):
    epoch = acquire()
    if expected is not None and expected != epoch:
        release()
        raise storage.StorageError("Background work belongs to an older storage binding")
    token = storage._epoch.set(epoch)
    lease = storage._lease.set(True)
    try:
        yield
    finally:
        storage._lease.reset(lease)
        storage._epoch.reset(token)
        release()

def background(function, *args, **kwargs):
    expected = storage.generation()
    def run():
        with reader(expected):
            return function(*args, **kwargs)
    return run

@contextmanager
def quiesce(timeout=30):
    global _exclusive
    repo = Repository()
    repo.initialize()
    repo.set_maintenance(True)
    with _condition:
        if _exclusive:
            raise storage.StorageError("Another lifecycle operation is running")
        _exclusive = True
    try:
        # Stop external writers (especially the Node recording process) before backup.
        for callback in tuple(_hooks.values()):
            callback()
        deadline = time.monotonic() + timeout
        with _condition:
            while _readers:
                left = deadline - time.monotonic()
                if left <= 0:
                    raise storage.StorageError("Active work has not stopped; no storage switch/reset was performed")
                _condition.wait(min(left, .25))
        with storage.internal():
            for callback in tuple(_after_hooks.values()):
                callback()
            yield
    finally:
        with _condition:
            _exclusive = False
            _condition.notify_all()
        # Maintenance remains enabled until explicit cancel, recovery or restart verification.

def resume():
    repo = Repository()
    if repo.exists():
        unfinished = [op for op in repo.operations() if op["state"] in ("running", "awaiting_restart", "recovery_required", 'rolling_back')]
        if unfinished:
            raise storage.StorageError("Finish or recover the pending operation before leaving maintenance")
        repo.set_maintenance(False)

def company_path(path):
    return path.startswith(("/platform/", "/superadmin/", "/site-settings/", "/screen-cast/", "/static/assets/",
                            "/static/branding/", "/static/subsystem-")) or path in ("/", "/login", "/logout", "/health", "/server-time", "/openapi.json", "/reference/login-gallery", "/static/script.js", "/static/professional.css", '/imports/context')

class StorageBoundary:
    def __init__(self, app):
        self.app = app
    async def __call__(self, scope, receive, send):
        if scope['type'] != 'http':
            return await self.app(scope, receive, send)
        company = company_path(scope['path'])
        if scope['path'].startswith('/assistant/conversations'):
            from http.cookies import SimpleCookie
            import sessions
            headers = dict(scope['headers'])
            authorization = headers.get(b'authorization', b'').decode()
            token = authorization[7:] if authorization.startswith('Bearer ') else ''
            if not authorization:
                cookie = SimpleCookie()
                cookie.load(headers.get(b'cookie', b'').decode())
                token = cookie['navika_media_session'].value if 'navika_media_session' in cookie else ''
            principal = sessions.get_session(token)
            company = bool(principal and principal.get('role') == 'superadmin')
        if scope['path'].startswith('/platform/') or (company and (scope['method'] in ('GET','HEAD','OPTIONS') or scope['path'] in ('/login','/logout'))):
            return await self.app(scope, receive, send)
        try:
            epoch = acquire(company=company)
        except storage.StorageError as exc:
            return await JSONResponse({"detail": str(exc), "storage_unavailable": True}, 503)(scope, receive, send)
        token = storage._epoch.set(epoch)
        lease = storage._lease.set(True)
        try:
            return await self.app(scope, receive, send)
        finally:
            storage._lease.reset(lease)
            storage._epoch.reset(token)
            release()

class ScopedStaticFiles:
    def __init__(self, key=None, processed=False, branding=False, company_subdir=None, company_fallback=None):
        self.key, self.processed, self.branding = key, processed, branding
        self.company_subdir, self.company_fallback = company_subdir, company_fallback
    async def __call__(self, scope, receive, send):
        # A new directory resolution for each request, not a cached pre-reset mount.
        if self.processed:
            from starlette.responses import FileResponse
            from starlette._utils import get_route_path
            name = get_route_path(scope).lstrip("/")
            try:
                path = storage.processed_asset(name)
            except (storage.StorageError, ValueError):
                return await JSONResponse({"detail": "Not found"}, 404)(scope, receive, send)
            if not path.is_file():
                return await JSONResponse({"detail": "Not found"}, 404)(scope, receive, send)
            return await FileResponse(path)(scope, receive, send)
        company_root = storage.persistent_root() / 'company'
        directory = (storage.child(company_root, self.company_subdir)
                     if self.company_subdir else storage.resolve(self.key))
        app = StaticFiles(directory=str(directory), check_dir=False)
        if self.company_fallback:
            from starlette._utils import get_route_path
            from starlette.exceptions import HTTPException as StarletteHTTPException
            path = get_route_path(scope).lstrip('/')
            try:
                response = await app.get_response(path, scope)
            except StarletteHTTPException as exc:
                if exc.status_code != 404:
                    raise
                response = None
            except (OSError, ValueError):
                response = None
            if response is None or response.status_code == 404:
                fallback = storage.child(company_root, self.company_fallback)
                fallback_app = StaticFiles(directory=str(fallback), check_dir=False)
                try:
                    response = await fallback_app.get_response(path, scope)
                except StarletteHTTPException as exc:
                    if exc.status_code != 404:
                        raise
                    response = JSONResponse({'detail':'Not found'}, status_code=404)
                except (OSError, ValueError):
                    response = JSONResponse({'detail':'Not found'}, status_code=404)
            async def output(message):
                if self.branding and message['type'] == 'http.response.start':
                    message['headers'] = list(message.get('headers', [])) + [(b'cache-control', b'no-cache')]
                await send(message)
            return await response(scope, receive, output)
        if not directory.is_dir():
            return await JSONResponse({'detail':'Not found'},404)(scope, receive, send)
        async def output(message):
            if self.branding and message['type'] == 'http.response.start':
                message['headers'] = list(message.get('headers', [])) + [(b'cache-control', b'no-cache')]
            await send(message)
        await app(scope, receive, output)

