"""Regression cases for the five final-review findings; disposable storage only."""
import ast
import json
import os
import stat
import subprocess
import threading
from types import SimpleNamespace
from pathlib import Path
from typing import Optional
from unittest.mock import Mock, patch

import pytest
from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.testclient import TestClient
from pydantic import BaseModel
from starlette.responses import JSONResponse

import auth
import runtime_security
import sessions
import spares_stock
import validation_service
import visual_transport
from file_safety import contained_file


@pytest.fixture
def device_app(tmp_path, monkeypatch):
    for module, key, value in [
        (auth, "USERS_FILE", tmp_path / "users.json"),
        (auth, "SUPERADMIN_FILE", tmp_path / "company.json"),
        (runtime_security, "DEVICES_FILE", tmp_path / "devices.json"),
        (sessions.settings_store, "SETTINGS_FILE", tmp_path / "settings.json"),
        (visual_transport, "STATE_FILE", tmp_path / "transport.json"),
    ]:
        monkeypatch.setattr(module, key, value)
    auth.add_user("fixture", "operator", "password-123", "Operator", role="admin")
    token, _ = runtime_security.issue_device("device-a", "operator")
    a = visual_transport.open_session("device-a", transport="native-adb-reverse")["session_id"]
    b = visual_transport.open_session("device-b", transport="native-adb-reverse")["session_id"]
    start = Mock(side_effect=lambda fault, workflow, actor, device, visual:
                 (True, "test", {"device_id": device, "started_by": actor, "visual_session_id": visual}))
    monkeypatch.setattr(validation_service, "start_session", start)
    app = FastAPI(dependencies=[Depends(runtime_security.authorize_request)])
    tree = ast.parse(Path(__file__).with_name("rag_server.py").read_text(encoding="utf-8"))
    names = {"ValidationStartRequest", "validation_start", "visual_events"}
    exec(compile(ast.Module(body=[n for n in tree.body if getattr(n, "name", None) in names], type_ignores=[]),
                 "rag_server.py", "exec"), {**globals(), "app": app})
    app.add_middleware(runtime_security.RuntimeSecurity)
    with TestClient(app) as client:
        yield client, {"Authorization": "Bearer " + token}, a, b, start


@pytest.mark.parametrize("media", ["application/json", "Application/JSON", "application/vnd.navika+json"])
@pytest.mark.parametrize("case,status", [("valid", 200), ("wrong-device", 403),
                                         ("wrong-session", 403), ("missing-device", 422)])
def test_parsed_device_model_cannot_bypass_ownership(device_app, media, case, status):
    client, headers, a, b, start = device_app
    payload = {"fault_id": "test", "workflow_id": "test", "device_id": "device-a",
               "visual_session_id": a, "started_by": "forged"}
    if case == "wrong-device":
        payload["device_id"] = "device-b"
    elif case == "wrong-session":
        payload["visual_session_id"] = b
    elif case == "missing-device":
        del payload["device_id"]
    response = client.post("/validation/session", headers={**headers, "Content-Type": media}, content=json.dumps(payload))
    assert response.status_code == status
    if status == 200:
        assert response.json()["device_id"] == "device-a"
        assert response.json()["started_by"] == "operator"
    else:
        start.assert_not_called()


@pytest.mark.parametrize("query", [
    "device_id=device-a&device_id=device-b", "device_id=device-b&device_id=device-a",
    "device_id=&device_id=device-a", "device_id=device-a&%64evice_id=device-a",
    "session_id={a}&session_id={b}", "session_id={b}&session_id={a}",
    "visual_session_id={a}&visual_session_id={a}",
])
def test_duplicate_identity_parameters_are_rejected(device_app, query):
    client, headers, a, b, _ = device_app
    query = query.format(a=a, b=b)
    response = client.get("/visual/events?" + query, headers=headers)
    assert response.status_code == 422


def test_query_session_owner_matches_credential(device_app):
    client, headers, a, b, _ = device_app
    assert client.get(f"/visual/events?device_id=device-a&session_id={b}", headers=headers).status_code == 403
    assert client.get(f"/visual/events?device_id=device-a&session_id={a}", headers=headers).status_code == 200


def test_production_registers_shared_authorization_dependency():
    tree = ast.parse(Path(__file__).with_name("rag_server.py").read_text(encoding="utf-8"))
    assignment = next(n for n in tree.body if isinstance(n, ast.Assign)
                      and any(isinstance(target, ast.Name) and target.id == "app" for target in n.targets))
    dependency = next(keyword.value for keyword in assignment.value.keywords if keyword.arg == "dependencies")
    assert "runtime_security.authorize_request" in ast.unparse(dependency)


def test_unity_registration_event_delivery_and_revocation(device_app):
    import logging
    _, headers, _, foreign_session, _ = device_app
    app = FastAPI(dependencies=[Depends(runtime_security.authorize_request)])
    names = {"VisualSessionRequest", "get_current_session", "visual_session", "visual_events"}
    tree = ast.parse(Path(__file__).with_name("rag_server.py").read_text(encoding="utf-8"))
    namespace = {**globals(), "app": app, "log": logging.getLogger(__name__),
                 "visual_guide_service": SimpleNamespace(rebind_device_session=Mock(return_value=[]))}
    exec(compile(ast.Module(body=[n for n in tree.body if getattr(n, "name", None) in names], type_ignores=[]),
                 "rag_server.py", "exec"), namespace)
    app.add_middleware(runtime_security.RuntimeSecurity)
    payload = {"device_id": "device-a", "app_version": "3.0.0", "transport": "native-adb-reverse"}
    with TestClient(app) as client:
        assert client.post("/visual/session", json=payload).status_code == 401
        registered = client.post("/visual/session", headers=headers, json=payload)
        assert registered.status_code == 200
        session_id = registered.json()["session_id"]
        instruction = {"instruction": "Open the SCG.", "machine": "PCR", "part": "SCG", "action": "Open"}
        event = visual_transport.enqueue_event(session_id, "visual_guide_step", instruction)
        path = f"/visual/events?device_id=device-a&session_id={session_id}&cursor=0"
        received = client.get(path, headers=headers)
        assert received.status_code == 200
        assert received.json()["events"][0]["id"] == event["id"]
        assert received.json()["events"][0]["instruction"] == instruction["instruction"]
        assert client.get(f"/visual/events?device_id=device-a&session_id={foreign_session}", headers=headers).status_code == 403
        runtime_security.revoke_device("device-a")
        assert client.get(path, headers=headers).status_code == 401


@pytest.mark.parametrize("contents", [b"{broken", b"[]", b"{}", b'{"stock":{}}',
    b'{"tracking_started":"test","stock":{},"movements":{},"logbook_applied":{}}'])
def test_invalid_stock_preserved_on_read_and_direct_write(tmp_path, monkeypatch, contents):
    path = tmp_path / "stock.json"
    monkeypatch.setattr(spares_stock, "STOCK_FILE", path)
    path.write_bytes(contents)
    for action in (lambda: spares_stock.snapshot([], []), lambda: spares_stock._save(spares_stock._empty())):
        with pytest.raises(spares_stock.StockRecoveryRequired, match="recovery"):
            action()
        assert path.read_bytes() == contents


def test_missing_and_valid_stock_are_distinct(tmp_path, monkeypatch):
    path = tmp_path / "stock.json"
    monkeypatch.setattr(spares_stock, "STOCK_FILE", path)
    assert spares_stock._load() is None
    spares_stock.snapshot([], [])
    first = path.read_bytes()
    assert spares_stock._load()["stock"] == {}
    spares_stock.snapshot([], [])
    assert path.read_bytes() == first


@pytest.mark.parametrize("operation", ["read", "history", "adjust"])
def test_stock_routes_report_recovery_without_writing(tmp_path, monkeypatch, operation):
    path = tmp_path / "stock.json"
    monkeypatch.setattr(spares_stock, "STOCK_FILE", path)
    original = b'{"stock":{}}'
    path.write_bytes(original)
    app = FastAPI()
    names = {"stock_recovery_error", "SpareStockAdjustRequest", "spares_stock_list",
             "spares_stock_history", "spares_stock_adjust"}
    tree = ast.parse(Path(__file__).with_name("rag_server.py").read_text(encoding="utf-8"))
    namespace = {**globals(), "app": app,
                 "get_current_session": lambda: {"username": "fixture", "role": "admin"},
                 "require_admin_role": lambda: {"username": "fixture", "role": "admin"},
                 "_sync_spares_stock": lambda: [],
                 "spare_parts": SimpleNamespace(list_spares=lambda: [{"id": "part", "name": "Part"}]),
                 "logbook": SimpleNamespace(list_entries=lambda _: []), "audit_log": Mock()}
    exec(compile(ast.Module(body=[n for n in tree.body if getattr(n, "name", None) in names], type_ignores=[]),
                 "rag_server.py", "exec"), namespace)
    with TestClient(app) as client:
        if operation == "adjust":
            response = client.post("/spares/stock/part/adjust", json={
                "mode": "set", "quantity": 1, "reason": "Correction"})
        else:
            response = client.get("/spares/stock" + ("/part/history" if operation == "history" else ""))
    assert response.status_code == 503
    assert response.json()["recovery_required"] is True
    assert path.read_bytes() == original
    namespace["audit_log"].append.assert_not_called()


@pytest.mark.parametrize("fail_replacement", [False, True])
def test_video_upload_and_replacement_share_reservations(tmp_path, monkeypatch, fail_replacement):
    import reference_videos as videos
    with monkeypatch.context() as patcher:
        patcher.setattr(videos, "VIDEOS_ROOT", tmp_path / "videos")
        patcher.setattr(videos, "METADATA_FILE", tmp_path / "videos.json")
        videos.VIDEOS_ROOT.mkdir()
        original = videos.VIDEOS_ROOT / "clip.mp4"
        original.write_bytes(b"original")
        videos.refresh_index()
        old_id = videos.id_for_path(original)
        videos.update_video(old_id, "Original", "", [])
        selected, release, upload_done = threading.Event(), threading.Event(), threading.Event()
        start_upload = threading.Barrier(2)
        reserve, save = videos._reserve_video_path, videos._save
        reservations, outcomes = [], {}

        def paused_reservation(candidate):
            target = reserve(candidate)
            reservations.append((threading.current_thread().name, target))
            if threading.current_thread().name == "replacement":
                selected.set()
                assert release.wait(10)
            return target

        def saving(data):
            if fail_replacement and threading.current_thread().name == "replacement":
                raise OSError("injected metadata failure")
            return save(data)

        patcher.setattr(videos, "_reserve_video_path", paused_reservation)
        patcher.setattr(videos, "_save", saving)

        def replace():
            try:
                outcomes["replacement"] = videos.replace_video_file(old_id, ".webm", lambda p: p.write_bytes(b"replacement"))
            except Exception as exc:
                outcomes["replacement"] = exc

        def upload():
            start_upload.wait(timeout=10)
            try:
                outcomes["upload"] = videos.add_video("clip", "", [], ".webm", lambda p: p.write_bytes(b"upload"))
            except Exception as exc:
                outcomes["upload"] = exc
            finally:
                upload_done.set()

        replacing = threading.Thread(target=replace, name="replacement")
        uploading = threading.Thread(target=upload, name="upload")
        replacing.start()
        try:
            assert selected.wait(10)
            uploading.start()
            start_upload.wait(timeout=10)
            assert not upload_done.is_set()
            assert [name for name, _ in reservations] == ["replacement"]
        finally:
            release.set()
            replacing.join(10)
            if uploading.ident:
                uploading.join(10)
        assert not replacing.is_alive() and not uploading.is_alive()
        assert not isinstance(outcomes["upload"], Exception)
        upload_path = videos._paths[outcomes["upload"]["id"]]
        assert upload_path.read_bytes() == b"upload"
        if fail_replacement:
            assert isinstance(outcomes["replacement"], OSError)
            assert original.read_bytes() == b"original"
        else:
            assert videos._paths[outcomes["replacement"]["id"]].read_bytes() == b"replacement"
            assert outcomes["replacement"]["id"] != outcomes["upload"]["id"]
        assert len(videos.list_videos()) == 2
        assert all(videos._paths[key].is_file() for key in json.loads(videos.METADATA_FILE.read_text())["videos"])
    videos.refresh_index()


@pytest.mark.parametrize("escape", ["../outside/file", "..\\outside\\file", "C:\\outside\\file", "C:relative", "\\\\server\\share\\file", "file:stream"])
def test_windows_path_escapes_are_rejected(tmp_path, escape):
    if os.name != "nt" and (":" in escape or escape.startswith("\\\\")):
        pytest.skip("Windows drive/UNC semantics")
    root = tmp_path / "root"
    root.mkdir()
    with pytest.raises(ValueError):
        contained_file(root, escape)


@pytest.mark.skipif(os.name != "nt", reason="NTFS junction/reparse-point behavior")
def test_windows_junction_cannot_escape_storage(tmp_path):
    root, outside = tmp_path / "root", tmp_path / "outside"
    root.mkdir()
    outside.mkdir()
    junction = root / "junction"
    # Both absolute paths are fixed beneath this test's disposable directory.
    assert junction.resolve().is_relative_to(tmp_path.resolve())
    result = subprocess.run(["cmd", "/c", "mklink", "/J", str(junction), str(outside)], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    try:
        assert junction.is_junction()
        assert junction.lstat().st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT
        with pytest.raises(ValueError):
            contained_file(root, "junction/file")
        with pytest.raises(ValueError):
            contained_file(root, "junction\\file")
    finally:
        junction.rmdir()  # Remove only the link; never recursively traverse its target.
