"""Real HTTP/session/storage boundaries with disposable state; no AI/device startup."""
import ast
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Optional
from unittest.mock import patch

import pytest
from fastapi import Depends, FastAPI, File, Form, Header, HTTPException, Request, Response, UploadFile, WebSocket
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.testclient import TestClient
from pydantic import BaseModel, Field

import audit_log
import auth
import documents
import file_safety
import logbook
import reference_videos
import runtime_security
import sessions
import spares_stock
import storage_resolver as storage
import storage_runtime
from types import SimpleNamespace
from starlette.concurrency import run_in_threadpool
from file_safety import copy_upload, valid_video_url


@pytest.fixture
def isolated(tmp_path, monkeypatch):
    for module, key, value in [
        (auth, "USERS_FILE", tmp_path / "users.json"),
        (auth, "SUPERADMIN_FILE", tmp_path / "company.json"),
        (runtime_security, "DEVICES_FILE", tmp_path / "devices.json"),
        (sessions.settings_store, "SETTINGS_FILE", tmp_path / "settings.json"),
        (audit_log, "LOG_FILE", tmp_path / "audit.jsonl"),
        (documents, "DOCUMENTS_FILE", tmp_path / "documents.json"),
        (documents, "UPLOAD_DIR", tmp_path / "uploads"),
        (logbook, "LOGBOOK_FILE", tmp_path / "logbook.json"),
    ]:
        monkeypatch.setattr(module, key, value)
    auth._failed_attempts.clear()
    yield tmp_path
    sessions._sessions.clear()


def app_for(root):
    names = {"get_current_session", "require_admin_role", "LoginRequest", "LoginResponse",
             "AdminActionResponse", "LogbookActionResponse", "login", "logout", "logbook_acknowledge",
             "require_permission", "documents_upload"}
    tree = ast.parse(Path(__file__).with_name("rag_server.py").read_text(encoding="utf-8"))
    app = FastAPI(dependencies=[Depends(runtime_security.authorize_request)])
    ns = {**globals(), "app": app, "MEDIA_DIR": root,
          'storage': SimpleNamespace(path=lambda key: root / 'logbook_videos', StorageError=storage.StorageError),
          "verify_login": auth.verify_login, "get_user_permissions": auth.get_user_permissions,
          "contained_file": file_safety.contained_file}
    exec(compile(ast.Module(body=[n for n in tree.body if getattr(n, "name", None) in names],
                            type_ignores=[]), "rag_server.py", "exec"), ns)
    app.include_router(runtime_security.create_router(ns["require_admin_role"], ns["get_current_session"]))
    app.add_middleware(runtime_security.RuntimeSecurity)
    (root / "uploads").mkdir(exist_ok=True)
    app.mount("/static/uploaded_documents", StaticFiles(directory=root / "uploads"))
    (root / "sample.mp4").write_bytes(b"0123456789")

    @app.get("/quest/recordings/sample/file")
    def media():
        return FileResponse(root / "sample.mp4")

    class DevicePayload(BaseModel):
        device_id: str = ""
        started_by: str = ""

    @app.post("/validation/session")
    def operation(req: DevicePayload = Depends(runtime_security.device_request(DevicePayload))):
        return {"success": True, **req.model_dump()}

    @app.get("/visual/events")
    def events():
        return {"events": []}

    return app


def user_headers(role="user"):
    token, _ = sessions.create_session("operator", role)
    return {"Authorization": "Bearer " + token}


def test_auth_import_never_creates_or_migrates_files(isolated):
    folder = isolated / "import-only"
    backend = folder / "backend"
    backend.mkdir(parents=True)
    for name in ("auth.py", "settings_store.py", "file_safety.py", 'storage_resolver.py', 'platform_metadata.py'):
        shutil.copy2(Path(__file__).with_name(name), backend / name)
    (folder / "data").mkdir()
    original = b'{"users":[{"username":"legacy","password":"unchanged"}]}'
    (folder / "data/users.json").write_bytes(original)
    env = {**os.environ, "PYTHONPATH": str(backend)}
    subprocess.run([sys.executable, "-B", "-c", "import auth"], cwd=folder, env=env, check=True)
    assert (folder / "data/users.json").read_bytes() == original
    assert not (backend / ".superadmin.json").exists()


def test_company_provisioning_is_explicit_and_hashed(isolated):
    auth.SUPERADMIN_FILE.write_text('{"username":"company"}')
    assert not auth.verify_login("company", "predictable-value", "admin").success
    before = auth.SUPERADMIN_FILE.read_bytes()
    with pytest.raises(ValueError):
        auth.provision_superadmin("company", "secure-company-password")
    assert auth.SUPERADMIN_FILE.read_bytes() == before
    auth.provision_superadmin("company", "secure-company-password", replace=True)
    assert auth.verify_login("company", "secure-company-password", "admin").success
    assert "secure-company-password" not in auth.SUPERADMIN_FILE.read_text()
    with pytest.raises(ValueError):
        auth.provision_superadmin("company", "short", replace=True)


def test_pre_phase1_password_hash_credential_requires_provisioning(isolated):
    # The removed first-run bootstrap wrote {"username","password_hash"} for a random
    # password shown once in the log; that format never authorizes a login.
    auth.SUPERADMIN_FILE.write_text(json.dumps({"username": "superadmin", "password_hash": auth._hash_password("old-generated-password")}))
    assert not auth.verify_login("superadmin", "old-generated-password", "admin").success
    assert not auth.verify_login("PlatformAdmin", "old-generated-password", "admin").success
    auth.provision_superadmin("PlatformAdmin", "secure-company-password", replace=True)
    assert not auth.verify_login("superadmin", "secure-company-password", "admin").success
    result = auth.verify_login("PlatformAdmin", "secure-company-password", "admin")
    assert result.success and result.role == "superadmin"
    assert set(json.loads(auth.SUPERADMIN_FILE.read_text())) == {"username", "password", "version"}


def test_provision_command_verifies_backup_and_never_prints_password(isolated, monkeypatch, capsys):
    import provision_security
    original = b'{"username":"company"}'
    auth.SUPERADMIN_FILE.write_bytes(original)
    backup = isolated / "protected-backup"
    monkeypatch.setattr(sys, "argv", ["provision", "--username", "company", "--replace", "--backup-dir", str(backup)])
    monkeypatch.setattr("builtins.input", lambda _: "REPLACE PLATFORM CREDENTIAL")
    monkeypatch.setattr(provision_security.getpass, "getpass", lambda _: "new-secure-company-password")
    provision_security.main()
    assert next(backup.glob("*.json")).read_bytes() == original
    assert auth.verify_login("company", "new-secure-company-password").success
    out = capsys.readouterr().out
    assert "new-secure-company-password" not in out
    assert "Platform Admin credential replaced for username: company" in out
    assert "Verified: the NAVIKA login accepts this credential." in out and str(next(backup.glob("*.json"))) in out
    assert "Restart NAVIKA" in out


def test_failed_backup_prevents_credential_replacement(isolated, monkeypatch):
    import provision_security
    original = b'{"username":"company"}'
    auth.SUPERADMIN_FILE.write_bytes(original)
    monkeypatch.setattr(sys, "argv", ["provision", "--username", "company", "--replace", "--backup-dir", str(isolated / "backup")])
    monkeypatch.setattr("builtins.input", lambda _: "REPLACE PLATFORM CREDENTIAL")
    monkeypatch.setattr(provision_security.shutil, "copyfile", lambda source, target: target.write_bytes(b"bad"))
    with pytest.raises(RuntimeError, match="Backup verification"):
        provision_security.main()
    assert auth.SUPERADMIN_FILE.read_bytes() == original


def test_account_atomic_failure_and_concurrent_updates(isolated):
    auth._save_users([])
    original = auth.USERS_FILE.read_bytes()
    with patch.object(file_safety.os, "replace", side_effect=OSError("full")):
        with pytest.raises(OSError):
            auth.add_user("boss", "one", "password-123", "One")
    assert auth.USERS_FILE.read_bytes() == original
    assert not list(isolated.glob("*.tmp"))
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(lambda i: auth.add_user("boss", str(i), "password-123", "Person"), range(4)))
    assert all(result[0] for result in results)
    assert len(auth._load_users()) == 4


def test_new_accounts_enforce_password_limits_without_changing_existing_accounts(isolated):
    for password in ("short", "x" * 73):
        assert not auth.add_user("boss", "operator", password, "Operator")[0]
    assert not auth.USERS_FILE.exists()


@pytest.mark.parametrize("operation", ["demote", "delete"])
def test_concurrent_account_changes_cannot_remove_last_admin(isolated, operation):
    auth.add_user("company", "first", "password-123", "First", role="admin")
    auth.add_user("company", "second", "password-123", "Second", role="admin")
    def change(username):
        if operation == "delete":
            return auth.delete_user("company", username)
        return auth.update_user_account("company", username, username, "user")
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(change, ["first", "second"]))
    assert sum(result[0] for result in results) == 1
    assert sum(user["role"] == "admin" for user in auth._load_users()) == 1


def test_reference_backups_do_not_collide(isolated, monkeypatch):
    import fault_data_store
    import reference_content_store
    source = isolated / "faults.json"
    source.write_text("[]")
    monkeypatch.setattr(fault_data_store, "FAULT_DATA_FILE", source)
    monkeypatch.setattr(fault_data_store, "BACKUP_DIR", isolated / "backups")
    fault_data_store._backup_locked()
    fault_data_store._backup_locked()
    assert len(list((isolated / "backups").iterdir())) == 2
    content = isolated / "reference.json"
    content.write_text("{}")
    monkeypatch.setattr(reference_content_store, "BACKUP_DIR", isolated / "reference-backups")
    reference_content_store._write_unlocked("test", {"revision": 1}, content)
    reference_content_store._write_unlocked("test", {"revision": 2}, content)
    assert len(list((isolated / "reference-backups").iterdir())) == 2


def test_media_cookie_login_range_csrf_and_logout(isolated):
    auth.add_user("boss", "operator", "password-123", "Operator")
    with TestClient(app_for(isolated)) as client:
        assert client.get("/quest/recordings/sample/file").status_code == 401
        login = client.post("/login", json={"username": "operator", "password": "password-123"})
        assert login.json()["success"]
        assert "HttpOnly" in login.headers["set-cookie"]
        assert "SameSite=strict" in login.headers["set-cookie"]
        media = client.get("/quest/recordings/sample/file", headers={"Range": "bytes=2-5"})
        assert media.status_code == 206 and media.content == b"2345"
        assert media.headers["cache-control"] == "private, no-store"
        assert client.post("/validation/session").status_code == 403
        assert client.post("/validation/session", headers={"Origin": "https://attacker.invalid"}).status_code == 403
        assert client.post("/validation/session", headers={"Origin": "http://testserver"}, json={}).status_code == 200
        token = login.json()["token"]
        assert client.post("/logout", headers={"Authorization": "Bearer " + token}).status_code == 200
        assert client.get("/quest/recordings/sample/file", headers={"Authorization": "Bearer " + token}).status_code == 401


def test_devices_are_scoped_revocable_and_hashed(isolated):
    auth.add_user("company", "operator", "password-123", "Operator", role="admin")
    with TestClient(app_for(isolated)) as client:
        assert client.post("/security/devices", json={"device_id": "quest"}).status_code == 401
        response = client.post("/security/devices", headers=user_headers("admin"), json={"device_id": "quest"})
        token = response.json()["token"]
        assert token not in runtime_security.DEVICES_FILE.read_text()
        headers = {"Authorization": "Bearer " + token}
        assert client.post("/validation/session", headers=headers, json={"device_id": "quest"}).status_code == 200
        bound = client.post("/validation/session", headers=headers, json={"device_id": "quest", "started_by": "spoof"}).json()
        assert bound["device_id"] == "quest" and bound["started_by"] == "operator"
        assert client.post("/validation/session", headers=headers, json={"device_id": "other"}).status_code == 403
        assert client.post("/security/devices", headers=headers, json={"device_id": "another"}).status_code == 403
        assert client.get("/quest/recordings/sample/file", headers=headers).status_code == 403
        assert client.get("/visual/events?device_id=someone-else", headers=headers).status_code == 403
        runtime_security.revoke_device("quest")
        assert client.post("/validation/session", headers=headers).status_code == 401
        assert token not in audit_log.LOG_FILE.read_text()


def test_account_change_revokes_device_even_when_cleanup_write_fails(isolated):
    auth.add_user("company", "operator", "password-123", "Operator", role="admin")
    auth.add_user("company", "backup-admin", "password-123", "Backup", role="admin")
    token, _ = runtime_security.issue_device("quest", "operator")
    assert sessions.get_session(token)
    auth.update_user_account("company", "operator", "Operator", "user")
    with patch.object(runtime_security, "atomic_json", side_effect=OSError("full")):
        sessions.invalidate_all_for_user("operator")
    assert sessions.get_session(token) is None


@pytest.mark.parametrize("module_name,function,path_key", [
    ("settings_store", "_save_locked", "SETTINGS_FILE"),
    ("maintenance_schedule", "_save", "SCHEDULE_FILE"),
    ("logbook", "_save", "LOGBOOK_FILE"),
    ("visual_transport", "_save", "STATE_FILE"),
    ("visual_guide_service", "_save_state", "STATE_FILE"),
    ("validation_service", "_save_state", "STATE_FILE"),
    ("documents", "_save", "DOCUMENTS_FILE"),
])
def test_corrupt_store_cannot_be_overwritten(isolated, monkeypatch, module_name, function, path_key):
    import importlib
    module = importlib.import_module(module_name)
    path = isolated / (module_name + ".json")
    monkeypatch.setattr(module, path_key, path)
    for damaged in (b"{truncated", b"[]"):
        path.write_bytes(damaged)
        with pytest.raises(ValueError, match="recovery"):
            getattr(module, function)({})
        assert path.read_bytes() == damaged


def test_all_production_http_operations_are_guarded_before_validation(isolated):
    """Register real route declarations, excluding heavyweight startup side effects."""
    tree = ast.parse(Path(__file__).with_name("rag_server.py").read_text(encoding="utf-8"))
    definitions = [node for node in tree.body if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef))
                   and node.name not in {"start_quest_gateway", "stop_quest_gateway"}]
    app = FastAPI()
    ns = {**globals(), "app": app}
    exec(compile(ast.Module(body=definitions, type_ignores=[]), "rag_server.py", "exec"), ns)
    # Verify/use the middleware registration from the production source itself.
    registration = [node for node in tree.body if isinstance(node, ast.Expr)
                    and isinstance(node.value, ast.Call)
                    and ast.unparse(node.value.func) == "app.add_middleware"]
    assert len(registration) == 2
    assert any('runtime_security.RuntimeSecurity' in ast.unparse(node) for node in registration)
    assert any('storage_runtime.StorageBoundary' in ast.unparse(node) for node in registration)
    exec(compile(ast.Module(body=registration, type_ignores=[]), "rag_server.py", "exec"), ns)
    checked = 0
    with TestClient(app) as client:
        for route in app.routes:
            path = getattr(route, "path", "")
            if not path or path in runtime_security.PUBLIC or path.startswith(runtime_security.PUBLIC_PREFIXES):
                continue
            for method in getattr(route, "methods", set()) - {"HEAD", "OPTIONS"}:
                target = re.sub(r"\{[^}]+\}", "unauthorized", path)
                assert client.request(method, target).status_code == 401, (method, path)
                checked += 1
    assert checked >= 90


def test_acknowledgement_validates_before_writing_and_rolls_back(isolated):
    logbook.add_entry("boss", {"defect": "Inspection"})
    with TestClient(app_for(isolated), raise_server_exceptions=False) as client:
        def post(ser="01", headers=None, suffix="mp4"):
            return client.post("/logbook/acknowledge", headers=headers, data={"ser": ser, "resolved": "true"},
                               files={"video_file": ("clip." + suffix, b"video-bytes")})
        assert post().status_code == 401
        assert post("../escape", user_headers()).status_code == 404
        assert not (isolated / "logbook_videos").exists()
        assert post(headers=user_headers(), suffix="html").status_code == 422
        with patch.object(logbook, "_save", side_effect=OSError("full")):
            assert post(headers=user_headers()).status_code == 500
        assert not list((isolated / "logbook_videos").iterdir())
        response = post(headers=user_headers())
        assert response.json()["success"]
        stored = logbook.list_entries()[0]["video"]
        assert "01_" not in stored and stored.endswith(".mp4")
        assert len(list((isolated / "logbook_videos").iterdir())) == 1
        for url, status in [("http://127.0.0.1:9000/clip.mp4", 200),
                            ("https://example.invalid/clip.mp4", 200),
                            ("javascript:alert(1)", 422),
                            ("/static/logbook_videos/../other.mp4", 422)]:
            response = client.post("/logbook/acknowledge", headers=user_headers(),
                                   data={"ser": "01", "resolved": "true", "video_url": url})
            assert response.status_code == status


def test_upload_limit_checked_before_handler(isolated, monkeypatch):
    monkeypatch.setenv("NAVIKA_MAX_UPLOAD_BYTES", "5")
    with TestClient(app_for(isolated)) as client:
        response = client.post("/validation/session", content=b"123456", headers=user_headers())
        assert response.status_code == 413


def test_chunked_upload_limits_for_users_and_devices(isolated, monkeypatch):
    auth.add_user("company", "operator", "password-123", "Operator", role="admin")
    token, _ = runtime_security.issue_device("quest", "operator")
    monkeypatch.setenv("NAVIKA_MAX_UPLOAD_BYTES", "8")
    with TestClient(app_for(isolated), raise_server_exceptions=False) as client:
        for headers in (user_headers(), {"Authorization": "Bearer " + token, "Content-Type": "application/json"}):
            response = client.post("/validation/session", headers=headers, content=iter([b"123456789"]))
            assert response.status_code == 413


def test_deleted_document_bytes_never_served(isolated):
    ok, _, entry = documents.add_document("boss", "Test", "test.pdf", b"pdf")
    assert ok
    with TestClient(app_for(isolated)) as client:
        headers = user_headers()
        assert client.get(entry["url"], headers=headers).status_code == 200
        unlink = Path.unlink
        def busy(path, *args, **kwargs):
            if path == documents._stored_path(entry):
                raise PermissionError("in use")
            return unlink(path, *args, **kwargs)
        with patch.object(Path, "unlink", busy):
            documents.delete_document("boss", entry["id"])
        assert client.get(entry["url"], headers=headers).status_code == 404


def test_document_registration_and_delete_failure_preserve_original(isolated):
    documents.UPLOAD_DIR.mkdir()
    with patch.object(documents, "_save", side_effect=OSError("full")):
        with pytest.raises(OSError):
            documents.add_document("boss", "Test", "test.pdf", b"original")
    assert not list(documents.UPLOAD_DIR.iterdir())
    _, _, entry = documents.add_document("boss", "Test", "test.pdf", b"original")
    path = documents._stored_path(entry)
    with patch.object(documents, "_save", side_effect=OSError("full")):
        with pytest.raises(OSError):
            documents.delete_document("boss", entry["id"])
    assert path.read_bytes() == b"original"
    assert documents.list_documents()[0]["id"] == entry["id"]


def test_real_document_upload_authorization_and_failure_cleanup(isolated):
    with TestClient(app_for(isolated), raise_server_exceptions=False) as client:
        def upload(headers, content=b"document"):
            return client.post("/documents/upload", headers=headers,
                               files={"doc_file": ("sample.txt", content)}, data={"display_name": "Sample"})
        assert upload({}).status_code == 401
        assert upload(user_headers()).status_code == 403
        assert upload(user_headers("admin")).json()["success"]
        before = {path.name: path.read_bytes() for path in documents.UPLOAD_DIR.iterdir()}
        with patch.object(documents, "_save", side_effect=OSError("full")):
            assert upload(user_headers("admin")).status_code == 500
        assert {path.name: path.read_bytes() for path in documents.UPLOAD_DIR.iterdir()} == before


def test_streamed_document_limit_has_no_orphan(isolated, monkeypatch):
    import io
    monkeypatch.setenv("NAVIKA_MAX_UPLOAD_BYTES", "5")
    with pytest.raises(ValueError, match="limit"):
        documents.add_document_stream("boss", "Large", "sample.txt", io.BytesIO(b"123456"))
    assert not list(documents.UPLOAD_DIR.iterdir())


def test_audit_failure_does_not_disguise_committed_operation(isolated):
    with patch("builtins.open", side_effect=OSError("full")):
        assert audit_log.append("operator", "document.saved") is False


def test_audit_redacts_nested_credentials(isolated):
    audit_log.append("operator", "test", details={"password": "never-log", "nested": {"access_token": "also-secret"}})
    text = audit_log.LOG_FILE.read_text()
    assert "never-log" not in text and "also-secret" not in text
    assert "[redacted]" in text


def browser_fixture():
    """Explicit disposable browser server; reads web assets, never live stores."""
    import socket
    import tempfile
    import av
    import numpy as np
    import uvicorn
    from fastapi.staticfiles import StaticFiles

    with tempfile.TemporaryDirectory(prefix="navika-browser-test-") as directory, pytest.MonkeyPatch.context() as monkeypatch:
        root = Path(directory)
        setup = isolated.__wrapped__(root, monkeypatch)
        next(setup)
        try:
            auth.add_user("fixture", "operator", "browser-test-password", "Test Operator")
            app = app_for(root)
            project = Path(__file__).resolve().parent.parent
            app.mount("/static/assets", StaticFiles(directory=project / "web/assets"))
            app.mount("/static/branding", StaticFiles(directory=project / "Logo"))
            app.mount("/screen-cast", StaticFiles(directory=project / "screen_copy_web", html=True))

            @app.get("/")
            def index():
                return FileResponse(project / "web/index.html")

            @app.get("/static/script.js")
            def script():
                return FileResponse(project / "web/script.js", media_type="text/javascript")

            @app.get("/static/professional.css")
            def css():
                return FileResponse(project / "web/professional.css", media_type="text/css")

            @app.get("/health")
            def health():
                return {"status": "ok", "phase1_disposable": True}

            @app.get("/documents")
            def docs():
                return {"success": True, "files": documents.list_documents(),
                        "allowed_extensions": documents.allowed_extensions()}

            @app.get("/site-settings/branding")
            def branding():
                return {"site_name": "NAVIKA", "logo_path": "/static/branding/NavikaLogo.png"}

            @app.get("/site-settings/features")
            def features():
                return {}

            @app.get("/site-settings/announcement")
            def announcement():
                return {"enabled": False}

            @app.get("/reference/login-gallery")
            def gallery():
                return {"success": True, "images": []}

            @app.get("/server-time")
            def clock():
                return {"success": True, "time": auth.server_time_of_day(),
                        "date": time.strftime("%A, %d %B %Y")}

            documents.add_document("fixture", "Browser document", "sample.txt", b"Disposable browser document")
            with av.open(str(root / "sample.mp4"), "w") as out:
                stream = out.add_stream("libx264", rate=10)
                stream.width = stream.height = 64
                stream.pix_fmt = "yuv420p"
                for i in range(30):
                    frame = av.VideoFrame.from_ndarray(np.full((64, 64, 3), i * 8, dtype=np.uint8), format="rgb24")
                    for packet in stream.encode(frame):
                        out.mux(packet)
                for packet in stream.encode():
                    out.mux(packet)
            with socket.socket() as listener:
                listener.bind(("127.0.0.1", 0))
                print("PHASE1_BROWSER_URL=http://127.0.0.1:" + str(listener.getsockname()[1]), flush=True)
                uvicorn.Server(uvicorn.Config(app, log_level="warning")).run(sockets=[listener])
        finally:
            try:
                next(setup)
            except StopIteration:
                pass


if __name__ == "__main__":
    browser_fixture()
