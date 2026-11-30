"""Final Ship Management: role hierarchy, ship overrides, baseline protection,
registration states and the full reset/re-register cycle.

Only generated disposable installations are used (see test_phase2_platform's
installation fixture); no models, ADB or live data are touched."""
import ast
import json
import time
import uuid
from pathlib import Path
from typing import Optional

import pytest
from fastapi import Depends, FastAPI, Header, HTTPException, Request, Response
from fastapi.testclient import TestClient
from pydantic import BaseModel, Field

import audit_log
import auth
import content_registry as content
import import_store
import lifecycle_errors
import migration_service as migration
import platform_api
import platform_recovery as recovery
import reference_content_store
import runtime_security
import sessions
import ship_content_api
import ship_overrides as overrides
import ship_registry as ships
import spare_parts  # noqa: F401  (reads its catalogue at import; import before fixtures move roots)
import storage_resolver as storage
import storage_runtime
from platform_metadata import Repository
from file_safety import atomic_json
from test_phase2_platform import PASSWORD, installation, legacy_fixture, restart, uid  # noqa: F401

TOOLS = {"document_title": "Tools", "tools": [
    {"id": "TOOL-101", "category": "Measurement", "name": "Multimeter", "specification": "CAT III", "quantity": "1", "usage": "Voltage"},
    {"id": "TOOL-102", "category": "Torque Tools", "name": "Torque Wrench", "specification": "5-25 Nm", "quantity": "1", "usage": "Fasteners"}],
    "notes": ["Company note"]}
SAFETY = {"document_title": "Safety", "critical_warnings": [
    {"warning_id": "SAFETY-001", "category": "Electrical Hazard", "severity": "CRITICAL", "warning": "Lethal voltage", "requirement": "Power off"},
    {"warning_id": "SAFETY-002", "category": "RF Radiation", "severity": "HIGH", "warning": "RF exposure", "requirement": "Stop radiating"}],
    "safety_equipment_required": [{"equipment": "Nitrile Gloves", "purpose": "Hands", "mandatory_for": ["Cleaning"]}],
    "first_aid_electric_shock": [{"step": 1, "action": "Switch off"}], "general_safety_practices": ["Work in pairs"]}
SPARES = {"document_title": "Spares", "critical_onboard_spares": {"quantity_per_system": 1, "spares": [
    {"id": "ONB-001", "item": "TX Power Supply", "subsystem": "AAG", "criticality": "HIGH", "qty": 1}]},
    "base_and_depot_spares": {"categories": {"power_supplies": {"items": [{"item_id": "BD-001", "description": "DC Module", "qty": 2}]}}},
    "special_maintenance_tools": {"tools": [{"id": "SMT-001", "tool_name": "Lifting Elements", "usage": "Pedestal"}]}}
SUBSYSTEM = {"subsystem": "AAG", "full_name": "Active Antenna Group", "faults": [],
             "maintenance_tasks": {"monthly": [{"task_id": "MONTHLY-001", "task_name": "Inspect seals", "description": "Seals", "tools_required": ["Torch"], "duration_minutes": 15}],
                                   "annual": [{"task_id": "ANNUAL-001", "task_name": "Clean labels", "description": "Labels", "tools_required": [], "duration_minutes": 30}]},
             "test_procedures": [{"test_id": "AAG-001", "test_name": "Beam calibration", "purpose": "Calibrate", "procedure": ["Start"], "acceptance": "-30dB"}],
             "startup_procedure": {"steps": [{"step": 1, "action": "Power"}]}}


def company_fixtures(legacy):
    storage.ensure_root(storage.persistent_root())
    dataset = legacy / "data" / "Processed_Dataset"
    (dataset / "AAG").mkdir(parents=True, exist_ok=True)
    for name, value in {"tools_reference.json": TOOLS, "safety_precautions.json": SAFETY, "AAG/data.json": SUBSYSTEM}.items():
        (dataset / name).write_text(json.dumps(value), encoding="utf-8")
    (legacy / "data" / "spare_parts_catalog.json").write_text(json.dumps(SPARES), encoding="utf-8")
    shared = storage.persistent_root() / "company" / "revisions"
    for path in dataset.rglob("*.json"):
        target = shared / "data" / "Processed_Dataset" / path.relative_to(dataset)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(path.read_bytes())
    spare_target = shared / "data" / "spare_parts_catalog.json"
    spare_target.parent.mkdir(parents=True, exist_ok=True)
    spare_target.write_bytes((legacy / "data" / "spare_parts_catalog.json").read_bytes())
    logo = legacy / "Logo" / "NavikaLogo.png"
    if logo.is_file():
        logo_target = shared / "Logo" / logo.name
        logo_target.parent.mkdir(parents=True, exist_ok=True)
        logo_target.write_bytes(logo.read_bytes())


def register(name="Ship A", key=None, username="captain"):
    if not (Repository().exists() and ships.reference_ready()):
        plan = content.inventory()
        content.initialize_references(plan["inventory_id"], {row["path"]: "revision" for row in plan["files"] if row["classification"] is None})
    return ships.register(name, key or uid(), first_admin={"username": username, "password": PASSWORD})


@pytest.fixture(autouse=True)
def restore_module_caches():
    """Autouse without dependencies: set up before, and torn down after, the
    installation fixture's monkeypatch -- so the environment is already restored
    when module caches are rebuilt and later suites never see this file's
    synthetic catalogue."""
    # Entering maintenance runs after-hooks; rag_server's (registered when another
    # suite imports it) ends operational sessions, which would hide the 403s here.
    hooks = dict(storage_runtime._after_hooks)
    storage_runtime._after_hooks.clear()
    yield
    storage_runtime._after_hooks.clear()
    storage_runtime._after_hooks.update(hooks)
    import subsystem_walkthrough
    subsystem_walkthrough._records.cache_clear()
    overrides._cache.clear()
    try:
        spare_parts.reload()
    except (OSError, ValueError):
        pass


@pytest.fixture
def ship(installation):
    company_fixtures(installation[0])
    op = register()
    restart()
    _reload_reference_modules()
    return op


def _reload_reference_modules():
    import spare_parts
    import subsystem_walkthrough
    subsystem_walkthrough._records.cache_clear()
    spare_parts.reload()


def company_tree(root):
    return content.tree_manifest(root / "company" / "revisions")


def build_app():
    """Real rag_server dependencies/routes plus the real platform, import and ship-content routers."""
    import spare_parts
    import reference_gallery
    names = {"get_current_session", "require_permission", "require_superadmin", "require_admin_role", "require_ship_content",
             "_is_last_admin", "_account_policy", "AdminActionResponse", "AdminUsersResponse", "AdminUserActionRequest",
             "AdminAddUserRequest", "AdminSetPermissionsRequest", "AdminUserUpdateRequest", "SuperadminUserUpdateRequest", "UserInfo",
             "admin_list_users", "admin_add_user", "admin_delete_user", "admin_set_permissions", "admin_update_user",
             "superadmin_update_user", "SuperadminReferenceWriteRequest", "superadmin_reference_put", "superadmin_maintenance_put",
             "SuperadminMaintenanceWriteRequest", "SpareQuantityUpdateRequest", "reference_spare_quantity_update",
             "reference_tools", "reference_safety", "reference_spares", "LoginRequest", "LoginResponse", "login", "logout"}
    tree = ast.parse(Path(__file__).with_name("rag_server.py").read_text(encoding="utf-8"))
    app = FastAPI(dependencies=[Depends(runtime_security.authorize_request)])
    ns = {"app": app, "Depends": Depends, "Header": Header, "HTTPException": HTTPException, "Optional": Optional,
          "BaseModel": BaseModel, "Field": Field, "sessions": sessions, "audit_log": audit_log, "auth": auth,
          "list_users": auth.list_users, "add_user": auth.add_user, "delete_user": auth.delete_user,
          "set_user_permissions": auth.set_user_permissions, "update_user_account": auth.update_user_account,
          "reference_content_store": reference_content_store, "spare_parts": spare_parts, "reference_gallery": reference_gallery,
          "ship_overrides": overrides, "storage": storage, "verify_login": auth.verify_login,
          "get_user_permissions": auth.get_user_permissions, "runtime_security": runtime_security,
          "Response": Response, "Request": Request, "time": time}
    found = [node for node in tree.body if getattr(node, "name", None) in names]
    assert {node.name for node in found} == names
    exec(compile(ast.Module(body=found, type_ignores=[]), "rag_server.py", "exec"), ns)
    app.include_router(platform_api.create_router(ns["require_superadmin"]))
    app.include_router(ship_content_api.create_router(ns["require_ship_content"]))
    app.include_router(__import__("import_api").create_router(ns["get_current_session"], ns["require_superadmin"]))
    app.add_middleware(runtime_security.RuntimeSecurity)
    return app


def bearer(username, role):
    token, _ = sessions.create_session(username, role, auth.get_user_permissions(username))
    return {"Authorization": "Bearer " + token}


@pytest.fixture
def people(ship):
    assert auth.add_user("captain", "officer", PASSWORD, "Officer", "admin")[0]
    assert auth.add_user("captain", "tech", PASSWORD, "Tech", "user", ["users.manage"])[0]
    assert auth.add_user("captain", "viewer", PASSWORD, "Viewer", "user")[0]
    return {"company": bearer("company", "superadmin"), "ship_sa": bearer("captain", "ship_superadmin"),
            "admin": bearer("officer", "admin"), "user": bearer("viewer", "user"), "delegate": bearer("tech", "user")}


# ---------------------------------------------------------------- hierarchy

def test_registration_creates_bound_ship_superadmin(ship):
    current = Repository().state()
    member = Repository().membership("captain", current["active_ship_id"])
    assert member["role"] == "ship_superadmin"
    user = next(row for row in auth._load_users() if row["username"] == "captain")
    assert user["role"] == "ship_superadmin"
    result = auth.verify_login("captain", PASSWORD, "admin")
    assert result.success and result.role == "ship_superadmin"
    assert set(auth.get_user_permissions("captain")) == auth.KNOWN_PERMISSIONS
    session = sessions.get_session(sessions.create_session("captain", "ship_superadmin")[0])
    assert session["ship_id"] == current["active_ship_id"]
    company = sessions.get_session(sessions.create_session("company", "superadmin")[0])
    assert company["ship_id"] is None  # Company authority is never ship membership.
    assert Repository().account("company")["kind"] == "company"
    assert Repository().membership("company", current["active_ship_id"]) is None


def test_company_authority_is_not_inferred_from_users_json(ship):
    users = auth._load_users()
    users.append({"username": "forged", "full_name": "Forged", "role": "superadmin", "permissions": [], "password": auth._hash_password(PASSWORD)})
    file = storage.resolve("users")
    atomic_json(file, {"users": users}, private=True)  # Simulates a hand-edited account store.
    with pytest.raises(ValueError):
        content.validate_json(file, "users")
    result = auth.verify_login("forged", PASSWORD, "admin")
    assert not result.success and result.role is None
    assert auth.get_user_permissions("forged") == []


ROLE_MATRIX = [
    # (description, method, path, json, {role: expected status class})
    ("register ship", "post", "/platform/registrations", lambda: {"display_name": "Other", "request_key": uid()},
     {"company": 409, "ship_sa": 403, "admin": 403, "user": 403}),
    ("reset deployment", "post", "/platform/reset/preview", lambda: {"password": "wrong-password"},
     {"company": 409, "ship_sa": 403, "admin": 403, "user": 403}),
    ("migration/recovery", "post", "/platform/maintenance", lambda: {},
     {"company": 200, "ship_sa": 403, "admin": 403, "user": 403}),
    ("platform status", "get", "/platform/status", None,
     {"company": 200, "ship_sa": 403, "admin": 403, "user": 403}),
    ("company defaults", "put", "/superadmin/reference/tools", lambda: {"content": TOOLS},
     {"company": 200, "ship_sa": 200, "admin": 403, "user": 403}),
    ("company maintenance defaults", "put", "/superadmin/maintenance/AAG", lambda: {"maintenance_tasks": SUBSYSTEM["maintenance_tasks"]},
     {"company": 200, "ship_sa": 200, "admin": 403, "user": 403}),
    ("ship overrides read", "get", "/ship-content/tools", None,
     {"company": 200, "ship_sa": 200, "admin": 403, "user": 403}),
    ("ship overrides write", "post", "/ship-content/tools/items", lambda: {"collection": "tools", "fields": {"name": "RF Power Meter"}},
     {"company": 200, "ship_sa": 200, "admin": 403, "user": 403}),
    ("manage Ship SA", "post", "/admin/users/add", lambda: {"username": "sa" + uuid.uuid4().hex[:6], "password": PASSWORD, "full_name": "SA", "role": "ship_superadmin"},
     {"company": 200, "ship_sa": 403, "admin": 403, "user": 403}),
    ("manage Admin", "post", "/admin/users/add", lambda: {"username": "ad" + uuid.uuid4().hex[:6], "password": PASSWORD, "full_name": "Ad", "role": "admin"},
     {"company": 200, "ship_sa": 200, "admin": 200, "user": 403}),
    ("manage User", "post", "/admin/users/add", lambda: {"username": "us" + uuid.uuid4().hex[:6], "password": PASSWORD, "full_name": "Us", "role": "user"},
     {"company": 200, "ship_sa": 200, "admin": 200, "user": 403}),
    ("view imported data", "get", "/imports/packages", None,
     {"company": 200, "ship_sa": 200, "admin": 200, "user": 200}),
]


@pytest.mark.parametrize("description,method,path,body,expected", ROLE_MATRIX, ids=[row[0] for row in ROLE_MATRIX])
def test_role_by_route_matrix(people, description, method, path, body, expected):
    with TestClient(build_app(), raise_server_exceptions=False) as client:
        for role, status in expected.items():
            kwargs = {"headers": people[role]}
            if body is not None:
                kwargs["json"] = body()
            response = getattr(client, method)(path, **kwargs)
            assert response.status_code == status, (description, role, response.status_code, response.text)


def test_ship_superadmin_cannot_reach_company_or_escalate(people, installation):
    before = company_tree(installation[1])
    with TestClient(build_app(), raise_server_exceptions=False) as client:
        sa = people["ship_sa"]
        assert client.get("/platform/status", headers=sa).status_code == 403
        for path in ("/imports/staging", "/imports/receipts"):
            assert client.get(path, headers=sa).status_code == 200
        assert client.post("/superadmin/users/update", headers=sa, json={"target_username": "officer", "full_name": "x", "role": "admin"}).status_code in (403, 404)
        for role in ("superadmin", "company", "ship_superadmin"):
            response = client.post("/admin/users/add", headers=sa, json={"username": "x" + role, "password": PASSWORD, "full_name": "X", "role": role})
            assert response.status_code in (403, 422) or not response.json()["success"]
        # Promote an Admin to Ship SA / Company: refused.
        for role, status in (("ship_superadmin", 403), ("superadmin", 422)):
            response = client.post("/admin/users/update", headers=sa, json={"target_username": "officer", "full_name": "Officer", "role": role})
            assert response.status_code == status
        # Ship SA manages Admin/User: edit an Admin and remove a User.
        response = client.post("/admin/users/update", headers=sa, json={"target_username": "officer", "full_name": "Officer Two", "role": "admin"})
        assert response.status_code == 200 and response.json()["success"], response.text
        assert client.post("/admin/users/delete", headers=sa, json={"target_username": "viewer"}).json()["success"]
        # Ship SA cannot remove/demote another Ship SA (or itself).
        assert client.post("/admin/users/delete", headers=sa, json={"target_username": "captain"}).status_code in (200, 403)
        assert any(u["username"] == "captain" for u in auth._load_users())
    assert company_tree(installation[1]) == before


def test_admin_and_user_cannot_gain_ship_superadmin_by_manipulation(people):
    with TestClient(build_app(), raise_server_exceptions=False) as client:
        for actor in ("admin", "delegate"):
            headers = people[actor]
            response = client.post("/admin/users/add", headers=headers, json={"username": "esc" + actor, "password": PASSWORD, "full_name": "E", "role": "ship_superadmin"})
            assert response.status_code == 403
            response = client.post("/admin/users/update", headers=headers, json={"target_username": "viewer", "full_name": "V", "role": "ship_superadmin"})
            assert response.status_code == 403
            response = client.post("/admin/users/permissions", headers=headers, json={"target_username": "viewer", "permissions": ["ship_superadmin"]})
            assert response.status_code == 200 and not response.json()["success"]
            assert client.post("/admin/users/delete", headers=headers, json={"target_username": "captain"}).status_code == 403
        # The delegate (users.manage) cannot touch administrators either.
        assert client.post("/admin/users/delete", headers=people["delegate"], json={"target_username": "officer"}).status_code == 403
    assert next(u for u in auth._load_users() if u["username"] == "viewer")["role"] == "user"
    login = auth.verify_login("viewer", PASSWORD, "admin")
    assert not login.success


def test_last_ship_superadmin_is_protected(people):
    with TestClient(build_app(), raise_server_exceptions=False) as client:
        company = people["company"]
        response = client.post("/admin/users/delete", headers=company, json={"target_username": "captain"})
        assert not response.json()["success"]
        response = client.post("/superadmin/users/update", headers=company, json={"target_username": "captain", "full_name": "C", "role": "admin"})
        assert not response.json()["success"]
        with pytest.raises(ValueError):
            ships.set_membership("captain", False)
        # With a second Ship SA, the first may be demoted by the Company.
        assert client.post("/admin/users/add", headers=company, json={"username": "deputy", "password": PASSWORD, "full_name": "Deputy", "role": "ship_superadmin"}).json()["success"]
        response = client.post("/superadmin/users/update", headers=company, json={"target_username": "captain", "full_name": "C", "role": "admin"})
        assert response.json()["success"], response.text
    member = Repository().membership("deputy", Repository().state()["active_ship_id"])
    assert member["role"] == "ship_superadmin"
    assert Repository().membership("captain", Repository().state()["active_ship_id"])["role"] == "admin"


def test_ship_superadmin_requires_registered_ship(installation):
    ok, message = auth.add_user("fixture", "early", PASSWORD, "Early", "ship_superadmin")
    assert not ok and "registered ship" in message
    company_fixtures(installation[0])
    app = FastAPI()
    app.include_router(ship_content_api.create_router(lambda: {"username": "company", "role": "superadmin"}))
    with TestClient(app) as client:
        response = client.post("/ship-content/tools/items", json={"collection": "tools", "fields": {"name": "Too early"}})
    assert response.status_code == 409 and "Register a ship" in response.json()["detail"]
    assert not (installation[0] / "data" / "ship_overrides").exists()


def test_account_changes_invalidate_sessions_and_devices(people):
    device, _ = runtime_security.issue_device("officer-headset", "officer")
    assert runtime_security.device_session(device)
    with TestClient(build_app(), raise_server_exceptions=False) as client:
        assert client.post("/admin/users/update", headers=people["ship_sa"], json={"target_username": "officer", "full_name": "Officer", "role": "user", "password": "Another-password-1"}).json()["success"]
        assert client.get("/ship-content/tools", headers=people["admin"]).status_code == 401
    assert not runtime_security.device_session(device)


# ---------------------------------------------------------------- overrides

CASES = [
    # category, document, collection, baseline id, edited field, reader
    ("tools", None, "tools", "TOOL-102", "name", lambda: __import__("reference_gallery").get_tools_reference()["tools"]),
    ("safety", None, "critical_warnings", "SAFETY-001", "warning", lambda: __import__("reference_gallery").get_safety_precautions()["critical_warnings"]),
    ("safety", None, "safety_equipment", "name:nitrile-gloves", "purpose", lambda: __import__("reference_gallery").get_safety_precautions()["safety_equipment_required"]),
    ("maintenance", "AAG", "monthly", "MONTHLY-001", "task_name", lambda: __import__("subsystem_walkthrough").get_subsystem("AAG")["maintenance_tasks"]["monthly"]),
    ("procedures", "AAG", "test_procedures", "AAG-001", "test_name", lambda: __import__("subsystem_walkthrough").get_subsystem("AAG")["test_procedures"]),
    ("spares", None, "critical_onboard", "ONB-001", "item", lambda: __import__("spare_parts")._load_catalog()["critical_onboard_spares"]["spares"]),
]


def _identity(category, collection, item):
    if collection == "safety_equipment":
        return "name:" + "-".join(item["equipment"].lower().split())
    for key in ("id", "warning_id", "task_id", "test_id", "item_id"):
        if key in item:
            return item[key]


@pytest.mark.parametrize("category,document,collection,baseline_id,field,reader", CASES, ids=[c[0] + ":" + c[2] for c in CASES])
def test_override_lifecycle_per_category(people, installation, category, document, collection, baseline_id, field, reader):
    root = installation[1]
    before = company_tree(root)
    body = lambda extra=None: {"document": document, "collection": collection, **(extra or {})}
    with TestClient(build_app(), raise_server_exceptions=False) as client:
        sa = people["ship_sa"]
        baseline = reader()
        assert any(_identity(category, collection, item) == baseline_id for item in baseline)
        assert all(item.get("_provenance", {"source": "default"})["source"] == "default" for item in baseline)
        # Edit an inherited item.
        response = client.put(f"/ship-content/{category}/items/{baseline_id}", headers=sa, json=body({"fields": {field: "Ship wording"}}))
        assert response.status_code == 200, response.text
        edited = next(item for item in reader() if _identity(category, collection, item) == baseline_id)
        assert edited[field] == "Ship wording"
        assert edited["_provenance"]["source"] == "local" and edited["_provenance"]["ship_name"] == "Ship A"
        # Hide it: gone for this ship only.
        assert client.post(f"/ship-content/{category}/items/{baseline_id}/hide", headers=sa, json=body()).status_code == 200
        assert all(_identity(category, collection, item) != baseline_id for item in reader())
        listing = client.get(f"/ship-content/{category}", headers=sa, params={"document": document} if document else None).json()
        section = next(s for s in listing["collections"] if s["name"] == collection)
        assert next(i for i in section["items"] if i["_id"] == baseline_id)["_hidden"] is True
        # Restore: Company version returns unchanged.
        assert client.post(f"/ship-content/{category}/items/{baseline_id}/restore", headers=sa, json=body()).status_code == 200
        restored = next(item for item in reader() if _identity(category, collection, item) == baseline_id)
        original = next(item for item in baseline if _identity(category, collection, item) == baseline_id)
        assert {k: v for k, v in restored.items() if k != "_provenance"} == {k: v for k, v in original.items() if k != "_provenance"}
        # Add a ship-only item, then delete it.
        title = next(s for s in section["fields"] if s["required"])["name"]
        response = client.post(f"/ship-content/{category}/items", headers=sa, json=body({"fields": {title: "RF Power Meter"}}))
        assert response.status_code == 200, response.text
        added_id = response.json()["item_id"]
        assert added_id.startswith("SHIP-")
        added = [item for item in reader() if item.get(title) == "RF Power Meter"]
        assert len(added) == 1 and added[0]["_provenance"]["change"] == "added"
        assert client.post(f"/ship-content/{category}/items/{added_id}/restore", headers=sa, json=body()).status_code == 200
        assert not [item for item in reader() if item.get(title) == "RF Power Meter"]
        # Bad input never reaches storage.
        assert client.put(f"/ship-content/{category}/items/{baseline_id}", headers=sa, json=body({"fields": {"not_a_field": "x"}})).status_code == 422
        assert client.put(f"/ship-content/{category}/items/NOPE-999", headers=sa, json=body({"fields": {field: "x"}})).status_code == 422
    assert company_tree(root) == before


def test_spares_quantity_writes_ship_override_not_company_catalog(people, installation):
    import spare_parts
    root = installation[1]
    before = company_tree(root)
    catalog = storage.resolve("spare_catalog")
    raw = catalog.read_bytes()
    with TestClient(build_app(), raise_server_exceptions=False) as client:
        for actor, quantity in (("admin", 4), ("ship_sa", 6)):
            response = client.put("/reference/spares/ONB-001/quantity", headers=people[actor], json={"location": "Critical onboard", "quantity": quantity})
            assert response.status_code == 200, response.text
            row = next(r for r in client.get("/reference/spares", headers=people["user"]).json()["items"] if r["id"] == "ONB-001")
            assert row["quantity"] == quantity and row["provenance"]["source"] == "local"
        response = client.put("/reference/spares/BD-001/quantity", headers=people["admin"], json={"location": "Base / depot", "quantity": 9})
        assert response.status_code == 200
        response = client.put("/reference/spares/SMT-001/quantity", headers=people["admin"], json={"location": "Special maintenance tools", "quantity": 3})
        assert response.status_code == 200
        assert client.put("/reference/spares/ONB-001/quantity", headers=people["user"], json={"location": "Critical onboard", "quantity": 1}).status_code == 403
        assert client.put("/reference/spares/MISSING/quantity", headers=people["admin"], json={"location": "Critical onboard", "quantity": 1}).status_code == 404
    assert catalog.read_bytes() == raw
    assert company_tree(root) == before
    assert storage.resolve("overrides").is_relative_to(storage.ship_root(Repository().state()["active_ship_id"]))
    assert {row["id"]: row["quantity"] for row in spare_parts.list_spares()}["BD-001"] == 9


def test_company_edit_reaches_ship_through_overrides(people, installation):
    with TestClient(build_app(), raise_server_exceptions=False) as client:
        assert client.put("/ship-content/tools/items/TOOL-102", headers=people["ship_sa"], json={"collection": "tools", "fields": {"usage": "Ship usage"}}).status_code == 200
        updated = json.loads(json.dumps(TOOLS))
        updated["tools"][1]["specification"] = "Company revision 2"
        assert client.put("/superadmin/reference/tools", headers=people["company"], json={"content": updated}).json()["success"]
        tool = next(t for t in client.get("/reference/tools", headers=people["user"]).json()["data"]["tools"] if t["id"] == "TOOL-102")
    assert tool["specification"] == "Company revision 2"  # Company change flows through.
    assert tool["usage"] == "Ship usage"                   # Ship change is kept.


def test_damaged_override_store_shows_company_content_and_refuses_writes(people):
    import reference_gallery
    atomic_json(storage.resolve("overrides") / "tools.json", {"schema_version": 99})
    assert [t["id"] for t in reference_gallery.get_tools_reference()["tools"]] == ["TOOL-101", "TOOL-102"]
    with TestClient(build_app(), raise_server_exceptions=False) as client:
        response = client.post("/ship-content/tools/items", headers=people["ship_sa"], json={"collection": "tools", "fields": {"name": "X"}})
        assert response.status_code == 422 and "recovery" in response.json()["detail"]


def test_maintenance_schedule_uses_effective_tasks(people):
    import maintenance_schedule
    with TestClient(build_app(), raise_server_exceptions=False) as client:
        sa = people["ship_sa"]
        assert client.post("/ship-content/maintenance/items/ANNUAL-001/hide", headers=sa, json={"document": "AAG", "collection": "annual"}).status_code == 200
        added = client.post("/ship-content/maintenance/items", headers=sa, json={"document": "AAG", "collection": "weekly", "fields": {"task_name": "Ship weekly check", "duration_minutes": 5}}).json()
    keys = {task["key"] for task in maintenance_schedule._task_catalogue()}
    assert "AAG:MONTHLY-001" in keys and "AAG:ANNUAL-001" not in keys
    assert "AAG:" + added["item_id"] in keys


# ---------------------------------------------------------------- registration / errors

def test_legacy_registration_error_is_friendly_over_http(installation):
    legacy_fixture(installation[0])
    with TestClient(build_app(), raise_server_exceptions=False) as client:
        response = client.post("/platform/registrations", headers=bearer("company", "superadmin"),
                               json={"display_name": "Vessel", "request_key": uid(), "first_admin": {"username": "skipper", "password": PASSWORD}})
        assert response.status_code == 409
        detail = response.json()["detail"]
        assert detail == "Existing NAVIKA data must be prepared before this installation can be registered."
        assert "ValueError" not in detail
        status = client.get("/platform/status", headers=bearer("company", "superadmin")).json()
    assert status["deployment"]["state"] == "needs_preparation"
    assert status["deployment"]["action"] == "prepare"


def test_deployment_states_and_friendly_operation_errors(installation):
    company_fixtures(installation[0])
    status = lambda: platform_api.deployment_status()
    assert status()["state"] == "no_ship"
    key = uid()
    plan = content.inventory()
    content.initialize_references(plan["inventory_id"], {row["path"]: "revision" for row in plan["files"] if row["classification"] is None})
    from unittest.mock import patch
    with patch.object(ships, "seed_references", side_effect=OSError("disk full at C:\\secret")), pytest.raises(OSError):
        ships.register("Ship A", key, first_admin={"username": "captain", "password": PASSWORD})
    state = status()
    assert state["state"] == "incomplete" and state["action"] == "continue_registration"
    public = [platform_api.public_operation(op) for op in Repository().operations()]
    assert all("Error" not in (op["error"] or "") and "secret" not in (op["error"] or "") for op in public)
    with pytest.raises(ValueError):
        ships.register("Ship B", uid(), first_admin={"username": "other", "password": PASSWORD})
    done = ships.register("Ship A", key, first_admin={"username": "captain", "password": PASSWORD})
    assert status()["state"] == "restart_required"
    restart()
    state = status()
    assert state["state"] == "ready" and state["ship"]["display_name"] == "Ship A"
    assert state["ship"]["ship_id"] == done["ship_id"]
    assert set(state["summary"]) >= {"documents", "logbook_entries", "videos", "imported_packages", "imported_sources", "ship_customizations"}


def test_fresh_registration_waits_for_company_content_then_continues_same_ship(installation):
    company_fixtures(installation[0])
    key = uid()
    first = ships.register("Ship A", key, first_admin={"username": "captain", "password": PASSWORD})
    assert first["step"] == "awaiting_reference_approval"
    state = platform_api.deployment_status()
    assert state["state"] == "incomplete" and state["action"] == "approve_references"
    plan = content.inventory()
    content.initialize_references(plan["inventory_id"], {row["path"]: "revision" for row in plan["files"] if row["classification"] is None})
    state = platform_api.deployment_status()
    assert state["action"] == "continue_registration" and state["request"]["first_admin"] == "captain"
    done = ships.register("Ship A", state["request"]["request_key"], first_admin={"username": "captain", "password": PASSWORD})
    assert done["ship_id"] == first["ship_id"] and done["operation_id"] == first["operation_id"]
    restart()
    assert platform_api.deployment_status()["state"] == "ready"


def test_registration_rejects_duplicate_and_company_usernames(installation):
    company_fixtures(installation[0])
    plan = content.inventory()
    content.initialize_references(plan["inventory_id"], {row["path"]: "revision" for row in plan["files"] if row["classification"] is None})
    for name in ("company", ""):
        with pytest.raises(ValueError):
            ships.register("Ship A", uid(), first_admin={"username": name, "password": PASSWORD})
    with pytest.raises(ValueError):
        ships.register("Ship A", uid(), first_admin={"username": "captain", "password": "short"})
    assert not Repository().state()["active_ship_id"]


@pytest.mark.parametrize("error,expected", [
    (ValueError("Existing operational data requires migration preview/rehearsal; use preparation mode"), "Existing NAVIKA data must be prepared before this installation can be registered."),
    (ValueError("Fresh Platform Admin authentication is required"), "The Platform Admin password was not accepted. Enter the provisioned Platform Admin password."),
    (OSError("C:\\NAVIKA_DATA\\ships\\x denied"), lifecycle_errors.GENERIC),
    (storage.StorageError("Storage binding changed; restart NAVIKA before operational use"), "NAVIKA must be restarted before continuing. Restart NAVIKA, then refresh this page."),
])
def test_error_mapping_never_exposes_internals(error, expected):
    message = lifecycle_errors.operator_message(error)
    assert message == expected
    assert type(error).__name__ not in message
    assert lifecycle_errors.operator_text(ships.safe_error(error)) == expected


def test_legacy_preparation_flow_migrates_ship_overrides(installation):
    """Prepare Existing Installation: the existing Phase 2 maintenance/inventory/
    rehearsal/activation path, with overrides made before migration carried
    into the new ship and the Company catalogue untouched."""
    import spare_parts
    legacy = installation[0]
    company_fixtures(legacy)
    legacy_fixture(legacy)
    spare_parts.reload()
    ships_state = platform_api.deployment_status
    assert ships_state()["state"] == "needs_preparation"
    raw_catalog = (legacy / "data" / "spare_parts_catalog.json").read_bytes()
    overrides.set_spare_quantity(spare_parts.company_catalog(), "ONB-001", "Critical onboard", 5, "captain")
    assert (legacy / "data" / "ship_overrides" / "spares.json").is_file()
    assert (legacy / "data" / "spare_parts_catalog.json").read_bytes() == raw_catalog
    registration = ships.register("Vessel", uid(), usernames=["captain", "tech"], prepare=True)
    state = ships_state()
    assert state["state"] == "preparing" and state["action"] == "inventory"
    with storage_runtime.quiesce():
        pass
    plan = migration.preview(registration["operation_id"])
    row = next(row for row in plan["files"] if row["path"] == "data/ship_overrides/spares.json")
    assert row["classification"] == "ship"
    decisions = {row["path"]: "revision" for row in plan["files"] if row["classification"] is None}
    op = migration.rehearse(registration["operation_id"], plan["inventory_id"], decisions, uid())
    state = ships_state()
    assert state["state"] == "preparing" and state["action"] == "activate"
    with pytest.raises(ValueError):
        migration.activate(op["operation_id"], "company", "not-the-company-password", "ACTIVATE " + op["ship_id"])
    migration.activate(op["operation_id"], "company", PASSWORD, "ACTIVATE " + op["ship_id"])
    assert ships_state()["state"] == "restart_required"
    restart()
    _reload_reference_modules()
    state = ships_state()
    assert state["state"] == "ready" and state["ship"]["display_name"] == "Vessel"
    assert storage.resolve("overrides").joinpath("spares.json").is_file()
    assert {r["id"]: r["quantity"] for r in spare_parts.list_spares()}["ONB-001"] == 5
    assert json.loads(storage.resolve("spare_catalog").read_text())["critical_onboard_spares"]["spares"][0]["qty"] == 1
    # Migrated accounts keep their roles; the Company then appoints the Ship Super Admin.
    assert auth.verify_login("captain", PASSWORD, "admin").role == "admin"
    assert auth.update_user_account("company", "captain", "Captain", "ship_superadmin")[0]
    assert auth.verify_login("captain", PASSWORD, "admin").role == "ship_superadmin"


def test_shared_branding_files_are_not_in_ship_inventory_or_changed(installation):
    """Shared branding stays in the Platform revision, regardless of its filename."""
    legacy = installation[0]
    name = "Equipment’s Control and BITE Unit (ECBU) Replacement .png"
    source = legacy / "Logo" / name
    source.write_bytes(b"approved fixture picture")
    company_fixtures(legacy)
    plan = content.inventory()
    assert "Logo/" + name not in {row["path"] for row in plan["files"]}
    before = content.sha(source)
    content.initialize_references(plan["inventory_id"], {})
    ships.register("Ship A", uid(), first_admin={"username": "captain", "password": PASSWORD})
    restart()
    assert content.verify_defaults()
    assert content.sha(source) == before
    assert not (storage.ship_root(Repository().state()["active_ship_id"]) / "images" / name).exists()
    preview = recovery.reset_preview("company", PASSWORD)
    recovery.execute_reset(preview["operation_id"], "company", PASSWORD, preview["payload"]["confirmation"])
    restart()
    assert Repository().operation(preview["operation_id"])["state"] == "complete"
    assert platform_api.deployment_status()["state"] == "no_ship"
    assert content.sha(source) == before


# ---------------------------------------------------------------- reset cycle

def test_full_reset_and_reregistration_starts_from_company_defaults(people, installation):
    import documents
    import logbook
    import reference_gallery
    import spare_parts
    root = installation[1]
    first = Repository().state()["active_ship_id"]
    company_before = company_tree(root)
    with TestClient(build_app(), raise_server_exceptions=False) as client:
        sa = people["ship_sa"]
        assert client.post("/ship-content/tools/items", headers=sa, json={"collection": "tools", "fields": {"name": "RF Power Meter"}}).status_code == 200
        assert client.put("/ship-content/tools/items/TOOL-102", headers=sa, json={"collection": "tools", "fields": {"name": "Digital Torque Wrench"}}).status_code == 200
        assert client.post("/ship-content/safety/items/SAFETY-002/hide", headers=sa, json={"collection": "critical_warnings"}).status_code == 200
        assert client.put("/reference/spares/ONB-001/quantity", headers=people["admin"], json={"location": "Critical onboard", "quantity": 7}).status_code == 200
    assert logbook.add_entry("captain", {"defect": "Ship A defect"})[0]
    assert documents.add_document("captain", "Ship A manual", "a.pdf", b"%PDF-a")[0]
    import test_imports
    import_store.initialize()
    _, manifest = test_imports.delivery(name="Sister Ship")
    assert import_store.receive(manifest["package_id"])["status"] == "published"
    assert overrides.count() == 4
    preview = recovery.reset_preview("company", PASSWORD)
    recovery.execute_reset(preview["operation_id"], "company", PASSWORD, preview["payload"]["confirmation"])
    restart()
    assert platform_api.deployment_status()["state"] == "no_ship"
    assert company_tree(root) == company_before
    quarantined = root / "quarantine" / preview["operation_id"] / "ship" / "overrides"
    assert (quarantined / "tools.json").is_file()
    second = register("Ship B", username="master")
    restart()
    _reload_reference_modules()
    assert second["ship_id"] != first
    assert overrides.count() == 0
    tools = reference_gallery.get_tools_reference()["tools"]
    assert [t["name"] for t in tools] == ["Multimeter", "Torque Wrench"]
    assert all("_provenance" not in t for t in tools)  # Company defaults only.
    assert len(reference_gallery.get_safety_precautions()["critical_warnings"]) == 2
    assert {r["id"]: r["quantity"] for r in spare_parts.list_spares()}["ONB-001"] == 1
    assert logbook.list_entries() == []
    assert documents.list_documents() == []
    assert import_store.packages() == []
    assert not auth.verify_login("captain", PASSWORD, "admin").success
    assert auth.verify_login("master", PASSWORD, "admin").role == "ship_superadmin"
    assert auth.verify_login("company", PASSWORD, "admin").role == "superadmin"


# ---------------------------------------------------------------- legacy deployment clear

def legacy_installation(legacy):
    """Company content plus synthetic legacy operational data, a Company conversation
    and a ship override, all in the legacy application layout."""
    company_fixtures(legacy)
    legacy_fixture(legacy)
    records = json.loads((legacy / "data" / "conversations.json").read_text(encoding="utf-8"))
    records["conversations"].append({"id": "company-chat", "user_id": "company", "messages": [], "created_at": "2020-02-03", "updated_at": "2020-02-03"})
    atomic_json(legacy / "data" / "conversations.json", records)
    overrides.add_item("tools", None, TOOLS, "tools", {"name": "Legacy-only meter"}, "captain")


def company_files(legacy):
    keep = [legacy / "data" / "spare_parts_catalog.json", legacy / "backend" / ".superadmin.json", legacy / "Logo" / "NavikaLogo.png"]
    return {**{str(p): content.sha(p) for p in keep}, **{row["path"]: row["sha256"] for row in content.tree_manifest(legacy / "data" / "Processed_Dataset")}}


def test_legacy_clear_preview_backup_quarantine_restart_then_register(installation):
    """legacy data + no active ship -> preview -> backup -> confirm -> quarantine ->
    restart verification -> clean unregistered state -> Company defaults remain ->
    a new ship registers from Company defaults."""
    import conversations
    import logbook
    import reference_gallery
    legacy, root = installation
    legacy_installation(legacy)
    company_before = company_files(legacy)
    state = platform_api.deployment_status()
    assert state["state"] == "needs_preparation" and state["clear"] is True
    with pytest.raises(ValueError, match="Fresh Platform Admin authentication"):
        recovery.reset_preview("company", "not-the-company-password")
    preview = recovery.reset_preview("company", PASSWORD)
    payload = preview["payload"]
    assert payload["scope"] == "legacy" and payload["confirmation"] == "RESET NAVIKA" and preview["ship_id"] is None
    paths = {row["path"] for row in payload["manifest"]}
    assert {"data/users.json", "data/logbook.json", "data/spares_stock.json", "data/maintenance_schedule.json", "data/conversations.json",
            "media/uploaded_documents/manual.pdf", "media/logbook_videos/a.mp4", "media/procedure_videos/lesson.mp4", "data/ship_overrides/tools.json"} <= paths
    assert not any(path.startswith(("data/Processed_Dataset", "Logo", "backend/.superadmin")) or path == "data/spare_parts_catalog.json" for path in paths)
    assert platform_api.deployment_status()["state"] == "reset_pending"
    assert platform_api.deployment_status()["scope"] == "legacy"
    with pytest.raises(ValueError, match="confirmation does not match"):
        recovery.execute_reset(preview["operation_id"], "company", PASSWORD, "RESET None")
    epoch = storage.device_epoch()
    done = recovery.execute_reset(preview["operation_id"], "company", PASSWORD, "RESET NAVIKA")
    assert done["state"] == "awaiting_restart"
    assert platform_api.deployment_status()["state"] == "restart_required"
    with pytest.raises(storage.StorageError):
        storage_runtime.acquire()  # Operational work waits for restart verification.
    assert storage.device_epoch() == epoch + 1
    restart()
    assert Repository().operation(preview["operation_id"])["state"] == "complete"
    state = platform_api.deployment_status()
    assert state["state"] == "no_ship" and state["clear"] is False
    assert not ships.legacy_has_operational_data()
    assert not any((legacy / path).exists() for path in payload["legacy_targets"])
    quarantine = root / "quarantine" / preview["operation_id"] / "legacy"
    assert (quarantine / "data" / "users.json").is_file() and (quarantine / "media" / "uploaded_documents" / "manual.pdf").is_file()
    assert (root / "backups" / preview["operation_id"] / "legacy" / "manifest.json").is_file()
    assert company_files(legacy) == company_before
    assert conversations._load("company")["conversations"] == []
    assert not auth.verify_login("captain", PASSWORD, "admin").success
    assert auth.verify_login("company", PASSWORD, "admin").role == "superadmin"
    register("Fresh Ship", username="master")
    restart()
    _reload_reference_modules()
    assert platform_api.deployment_status()["state"] == "ready"
    assert logbook.list_entries() == [] and overrides.count() == 0
    assert [t["name"] for t in reference_gallery.get_tools_reference()["tools"]] == ["Multimeter", "Torque Wrench"]
    assert auth.verify_login("master", PASSWORD, "admin").role == "ship_superadmin"


def test_legacy_clear_abandons_a_started_preparation(installation):
    legacy, root = installation
    legacy_installation(legacy)
    registration = ships.register("Vessel", uid(), usernames=["captain"], prepare=True)
    state = platform_api.deployment_status()
    assert state["state"] == "preparing" and state["clear"] is True
    preview = recovery.reset_preview("company", PASSWORD)
    assert preview["payload"]["abandoned_ships"] == [registration["ship_id"]]
    recovery.execute_reset(preview["operation_id"], "company", PASSWORD, "RESET NAVIKA")
    restart()
    assert platform_api.deployment_status()["state"] == "no_ship"
    assert Repository().operation(registration["operation_id"])["state"] == "cancelled"
    assert not storage.ship_root(registration["ship_id"]).exists()
    assert (root / "quarantine" / preview["operation_id"] / "ships" / registration["ship_id"] / "storage_identity.json").is_file()


def test_interrupted_legacy_clear_offers_retry_then_rolls_back_exactly(installation):
    from unittest.mock import patch
    legacy = installation[0]
    legacy_installation(legacy)
    registration = ships.register("Vessel", uid(), usernames=["captain"], prepare=True)
    before = content.tree_manifest(legacy)
    preview = recovery.reset_preview("company", PASSWORD)
    calls = []
    def interrupt(stage):
        calls.append(stage)
        if stage == "legacy_clear_moved" and len(calls) == 2:
            raise OSError("power loss")
    with patch.object(recovery, "checkpoint", interrupt), pytest.raises(OSError):
        recovery.execute_reset(preview["operation_id"], "company", PASSWORD, "RESET NAVIKA")
    state = platform_api.deployment_status()
    assert (state["state"], state["action"], state["kind"]) == ("recovery_required", "retry_reset", "reset")
    assert "OSError" not in state["reason"] and "power loss" not in state["reason"]
    # Retry completes from the half-moved state; the journal still matches every byte.
    recovery.execute_reset(preview["operation_id"], "company", PASSWORD, "RESET NAVIKA")
    restart()
    assert platform_api.deployment_status()["state"] == "no_ship"
    recovery.rollback(preview["operation_id"], "company", PASSWORD)
    restart()
    assert Repository().operation(preview["operation_id"])["state"] == "rolled_back"
    assert content.tree_manifest(legacy) == before
    assert Repository().operation(registration["operation_id"])["state"] == "incomplete"
    assert platform_api.deployment_status()["state"] == "preparing"
    assert auth.verify_login("captain", PASSWORD, "admin").role == "admin"


def test_legacy_clear_refuses_when_nothing_to_clear(installation):
    company_fixtures(installation[0])
    with pytest.raises(ValueError) as error:
        recovery.reset_preview("company", PASSWORD)
    assert lifecycle_errors.operator_message(error.value) == "Nothing to clear: no ship is registered and no ship or local data is present."
    assert not [op for op in Repository().operations() if op["kind"] == "reset"]


def test_interrupted_reset_and_activation_show_one_recovery_action(installation):
    from unittest.mock import patch
    import test_phase2_platform
    legacy = installation[0]
    company_fixtures(legacy)
    _, op, _ = test_phase2_platform.rehearsed(legacy)
    with patch.object(ships, "validate_ship", side_effect=OSError("disk")), pytest.raises(OSError):
        migration.activate(op["operation_id"], "company", PASSWORD, "ACTIVATE " + op["ship_id"])
    state = platform_api.deployment_status()
    assert (state["state"], state["action"], state["kind"]) == ("recovery_required", "retry_activation", "migration")
    migration.activate(op["operation_id"], "company", PASSWORD, "ACTIVATE " + op["ship_id"])
    restart()
    assert platform_api.deployment_status()["state"] == "ready"
    preview = recovery.reset_preview("company", PASSWORD)
    with patch.object(recovery, "backup_metadata", side_effect=OSError("disk")), pytest.raises(OSError):
        recovery.execute_reset(preview["operation_id"], "company", PASSWORD, preview["payload"]["confirmation"])
    state = platform_api.deployment_status()
    assert (state["state"], state["action"], state["kind"]) == ("recovery_required", "retry_reset", "reset")


ZERO = "00000000-0000-4000-8000-000000000000"
DEPLOYMENT_ROUTES = [("post", "/platform/registrations", {"display_name": "X", "request_key": ZERO}),
                     ("post", "/platform/reset/preview", {"password": PASSWORD}),
                     ("post", "/platform/reset/" + ZERO + "/execute", {"password": PASSWORD, "confirmation": "RESET NAVIKA"}),
                     ("post", "/platform/operations/" + ZERO + "/rollback", {"password": PASSWORD}),
                     ("post", "/platform/migration/" + ZERO + "/activate", {"password": PASSWORD, "confirmation": "x"}),
                     ("post", "/platform/migration/rehearse", {"inventory_id": "x", "decisions": {}, "registration_id": "x", "request_key": "x"}),
                     ("get", "/platform/references/inventory", None), ("post", "/platform/maintenance", {}), ("get", "/platform/status", None)]


def test_deployment_endpoints_refuse_ship_roles(people):
    with TestClient(build_app(), raise_server_exceptions=False) as client:
        for role in ("ship_sa", "admin", "user", "delegate"):
            for method, path, body in DEPLOYMENT_ROUTES:
                response = getattr(client, method)(path, headers=people[role], **({"json": body} if body is not None else {}))
                assert response.status_code == 403, (role, path, response.status_code)
    assert Repository().state()["maintenance"] == 0


def test_legacy_accounts_cannot_clear_or_prepare(installation):
    legacy_installation(installation[0])
    with TestClient(build_app(), raise_server_exceptions=False) as client:
        for username, role in (("captain", "admin"), ("tech", "user")):
            headers = bearer(username, role)
            for method, path, body in DEPLOYMENT_ROUTES:
                response = getattr(client, method)(path, headers=headers, **({"json": body} if body is not None else {}))
                assert response.status_code == 403, (username, path, response.status_code)
    assert ships.legacy_has_operational_data()
    assert not [op for op in Repository().operations() if op["kind"] == "reset"] if Repository().exists() else True



# ---------------------------------------------------------------- Platform Admin login (real routes)

def http_login(client, username, password, expected_role="admin"):
    return client.post("/login", json={"username": username, "password": password, "expected_role": expected_role}).json()


def test_platform_super_admin_login_end_to_end_without_developer_mode(people, monkeypatch):
    """POST /login -> role superadmin -> token -> /platform/status 200 -> logout -> 401,
    with the developer-time login disabled; restart keeps the provisioned credential."""
    monkeypatch.delenv("NAVIKA_ENABLE_DEVELOPER_TIME_LOGIN", raising=False)
    with TestClient(build_app(), raise_server_exceptions=False) as client:
        result = http_login(client, "company", PASSWORD)
        assert result["success"] and result["role"] == "superadmin" and result["token"]
        headers = {"Authorization": "Bearer " + result["token"]}
        assert client.get("/platform/status", headers=headers).status_code == 200
        assert client.post("/platform/reset/preview", headers=headers, json={"password": "not-the-password"}).status_code == 409
        assert client.post("/logout", headers=headers).status_code == 200
        assert client.get("/platform/status", headers=headers).status_code == 401
        for username, password in (("company", PASSWORD + "x"), ("platform", PASSWORD), ("Company", PASSWORD), (" company", PASSWORD)):
            denied = http_login(client, username, password)
            assert not denied["success"] and denied["token"] is None and denied["role"] is None
        # Restart: in-memory sessions end; the provisioned credential still signs in.
        sessions._sessions.clear()
        auth._failed_attempts.clear()
        restart()
        again = http_login(client, "company", PASSWORD)
        assert again["role"] == "superadmin"
        assert client.get("/platform/status", headers={"Authorization": "Bearer " + again["token"]}).status_code == 200


def test_ship_roles_sign_in_but_never_reach_platform_routes(people):
    with TestClient(build_app(), raise_server_exceptions=False) as client:
        for username, expected, tab in (("captain", "ship_superadmin", "admin"), ("officer", "admin", "admin"), ("viewer", "user", "user")):
            result = http_login(client, username, PASSWORD, tab)
            assert result["success"] and result["role"] == expected, username
            headers = {"Authorization": "Bearer " + result["token"]}
            for method, path, body in DEPLOYMENT_ROUTES:
                assert getattr(client, method)(path, headers=headers, **({"json": body} if body is not None else {})).status_code == 403, (username, path)
            assert client.post("/logout", headers=headers).status_code == 200
        assert not http_login(client, "viewer", PASSWORD, "admin")["success"]  # User accounts keep the User tab.


def test_users_json_superadmin_row_cannot_sign_in_as_platform(people):
    users = auth._load_users()
    users.append({"username": "forged-platform", "full_name": "Forged", "role": "superadmin", "permissions": [], "password": auth._hash_password(PASSWORD)})
    atomic_json(storage.resolve("users"), {"users": users}, private=True)
    with TestClient(build_app(), raise_server_exceptions=False) as client:
        result = http_login(client, "forged-platform", PASSWORD)
    assert not result["success"] and result["token"] is None



# ---------------------------------------------------------------- PlatformAdmin / superadmin separation

def test_platform_admin_and_ship_superadmin_authenticate_independently(installation, monkeypatch):
    """PlatformAdmin (provisioned password, internal role superadmin) and the ship's
    "superadmin" (registration password, role ship_superadmin) coexist; reset removes
    only the ship account, and re-registration sets a new ship password."""
    company_fixtures(installation[0])
    auth.provision_superadmin("PlatformAdmin", PASSWORD, replace=True)
    monkeypatch.setenv("NAVIKA_DEV_TIME_PASSWORD", "true")
    instant = time.mktime((2026, 10, 27, 10, 15, 30, 0, 0, -1))
    monkeypatch.setattr(auth.time, "time", lambda: instant)
    clock = auth._dev_time_password_candidates(instant)[0].decode()
    ship_password = "Ship-registration-password-2036"
    plan = content.inventory()
    content.initialize_references(plan["inventory_id"], {row["path"]: "revision" for row in plan["files"] if row["classification"] is None})
    ships.register("Ship A", uid(), first_admin={"username": "superadmin", "password": ship_password})
    restart()
    member = Repository().membership("superadmin", Repository().state()["active_ship_id"])
    assert member["role"] == "ship_superadmin"
    assert next(u for u in auth._load_users() if u["username"] == "superadmin")["role"] == "ship_superadmin"
    assert Repository().account("PlatformAdmin")["kind"] == "company"
    with TestClient(build_app(), base_url="http://127.0.0.1", client=("127.0.0.1", 50000), raise_server_exceptions=False) as client:
        def sign_in(username, password):
            return client.post("/login", json={"username": username, "password": password, "expected_role": "admin"}).json()
        audit_before = audit_log.read()
        platform = sign_in("PlatformAdmin", clock)
        failed_platform = sign_in("PlatformAdmin", "incorrect-clock-password")
        ship = sign_in("superadmin", ship_password)
        assert not failed_platform["success"]
        assert platform["role"] == "superadmin" and ship["role"] == "ship_superadmin"
        new_audit = audit_log.read()
        assert any(row["action"] == "superadmin.login_failed" for row in new_audit if row not in audit_before)
        assert any(row["action"] == "superadmin.login" and row["details"].get("method") == "developer_time" for row in new_audit if row not in audit_before)
        p_headers, s_headers = ({"Authorization": "Bearer " + r["token"]} for r in (platform, ship))
        assert client.get("/platform/status", headers=p_headers).status_code == 200
        assert client.get("/platform/status", headers=s_headers).status_code == 403
        assert client.get("/ship-content/tools", headers=s_headers).status_code == 200
        assert not sign_in("superadmin", PASSWORD)["success"]
        assert not sign_in("PlatformAdmin", ship_password)["success"]
        assert not sign_in("PlatformAdmin", "Edgeforce@0000")["success"]
        # The time-based password also confirms the reset (direct local request).
        preview = client.post("/platform/reset/preview", headers=p_headers, json={"password": clock}).json()
        assert preview["state"] == "preview"
        done = client.post("/platform/reset/" + preview["operation_id"] + "/execute", headers=p_headers,
                           json={"password": clock, "confirmation": preview["confirmation"]}).json()
        assert done["state"] == "awaiting_restart"
        sessions._sessions.clear()
        restart()
        assert not sign_in("superadmin", ship_password)["success"]
        assert sign_in("PlatformAdmin", clock)["role"] == "superadmin"
        assert sign_in("PlatformAdmin", PASSWORD)["role"] == "superadmin"
        new_password = "Second-ship-password-2036"
        ships.register("Ship B", uid(), first_admin={"username": "superadmin", "password": new_password})
        restart()
        assert not sign_in("superadmin", ship_password)["success"]
        assert sign_in("superadmin", new_password)["role"] == "ship_superadmin"


def test_registration_refuses_the_platform_name_for_the_ship_account(installation):
    company_fixtures(installation[0])
    auth.provision_superadmin("PlatformAdmin", PASSWORD, replace=True)
    for name in ("PlatformAdmin", "platformadmin"):
        with pytest.raises(ValueError, match="distinct"):
            register("Ship A", username=name)
