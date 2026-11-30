"""All signed-in NAVIKA roles can operate the shared headset; isolated HTTP tests."""
import ast
import logging
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient

import auth
import runtime_security
import visual_transport
from test_phase1_security import isolated, app_for


@pytest.fixture
def headset_app(isolated, monkeypatch):
    monkeypatch.setattr(visual_transport, "STATE_FILE", isolated / "transport.json")
    auth.add_user("fixture", "operator", "fixture-password", "Operator", role="user")
    auth.add_user("fixture", "administrator", "fixture-password", "Administrator", role="admin")
    auth.provision_superadmin("company", "fixture-company-password")
    transport = visual_transport.open_session("quest", "fixture", "native-adb-reverse")
    app = app_for(isolated)
    namespace = next(route.endpoint for route in app.routes if getattr(route, "path", "") == "/login").__globals__
    gateway = SimpleNamespace(
        get_status=Mock(return_value={"connected": True}),
        connect=Mock(return_value={"connected": True}),
        start_cast=Mock(return_value={"connected": True, "navika_cast": {"cast_state": "streaming"}}),
        GatewayError=type("GatewayError", (Exception,), {}),
    )
    guides = SimpleNamespace(start_session=Mock(return_value=("ok", "fixture", {
        "visual_guide_session_id": "guide", "fault_id": "fixture", "current_step": 1})))
    namespace.update(quest_gateway=gateway, visual_transport=visual_transport,
                     visual_guide_service=guides, log=logging.getLogger(__name__), list_users=auth.list_users)
    names = {"require_permission", "UserInfo", "AdminUsersResponse", "admin_list_users", "QuestCastStartRequest", "quest_status", "quest_connect",
             "quest_start_cast", "visual_sessions", "VisualGuideStartRequest", "visual_guide_start"}
    tree = ast.parse(Path(__file__).with_name("rag_server.py").read_text(encoding="utf-8"))
    exec(compile(ast.Module(body=[node for node in tree.body if getattr(node, "name", None) in names], type_ignores=[]),
                 "rag_server.py", "exec"), namespace)
    with TestClient(app) as client:
        yield client, transport, gateway, guides


@pytest.mark.parametrize("username,role", [("operator", "user"), ("administrator", "admin"), ("company", "superadmin")])
def test_every_signed_in_role_can_enroll_connect_cast_and_send_a_guide(headset_app, username, role):
    client, transport, gateway, guides = headset_app
    password = "fixture-company-password" if role == "superadmin" else "fixture-password"
    login = client.post("/login", json={"username": username, "password": password})
    assert login.json()["success"] is True
    assert login.json()["role"] == role
    headers = {"Authorization": "Bearer " + login.json()["token"]}
    enrollment = client.post("/security/devices", headers=headers, json={"device_id": "quest"})
    assert enrollment.status_code == 200
    assert enrollment.json()["persistent"] is True
    assert client.get("/quest/status", headers=headers).status_code == 200
    assert client.post("/quest/connect", headers=headers).status_code == 200
    assert client.post("/quest/start-cast", headers=headers, json={"mode": "widescreen"}).status_code == 200
    available = client.get("/visual/sessions", headers=headers)
    assert available.status_code == 200
    assert available.json()["sessions"][0]["session_id"] == transport["session_id"]
    sent = client.post("/visual-guides/sessions", headers=headers, json={
        "fault_id": "fixture", "original_question": "fixture instruction", "username": username,
        "device_id": "quest", "visual_session_id": transport["session_id"], "language": "en"})
    assert sent.status_code == 200
    assert sent.json()["success"] is True
    gateway.connect.assert_called_once()
    gateway.start_cast.assert_called_once()
    assert guides.start_session.call_args.args[2] == username
    if role == "user":
        assert client.post("/admin/users/list", headers=headers).status_code == 403
        runtime_security.issue_device("another-enrollment", "administrator")
        assert client.delete("/security/devices/another-enrollment", headers=headers).status_code == 403
    device_headers = {"Authorization": "Bearer " + enrollment.json()["token"]}
    assert client.post("/security/devices", headers=device_headers, json={"device_id": "other"}).status_code == 403
    assert client.post("/admin/users/list", headers=device_headers).status_code == 403
    if role == "user":
        # User-run setup can roll back its own failed delivery without Admin.
        assert client.delete("/security/devices/quest", headers=headers).status_code == 200
        assert runtime_security.device_session(enrollment.json()["token"]) is None
    else:
        other = runtime_security.issue_device("user-enrollment", "operator")[0]
        assert client.delete("/security/devices/user-enrollment", headers=headers).status_code == 200
        assert runtime_security.device_session(other) is None


def test_anonymous_requests_cannot_enroll_or_operate_a_headset(headset_app):
    client, _, gateway, _ = headset_app
    assert client.post("/security/devices", json={"device_id": "quest"}).status_code == 401
    assert client.post("/quest/connect").status_code == 401
    assert client.post("/quest/start-cast", json={"mode": "widescreen"}).status_code == 401
    gateway.connect.assert_not_called()
    gateway.start_cast.assert_not_called()
