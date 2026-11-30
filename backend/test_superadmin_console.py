"""Server rules behind the Super admin control center: number limits on
settings, the last administrator is always kept, 8-character passwords on the
Super Admin edit, and the 2 MB logo limit. Temporary files only; no AI weights."""
import ast
import json
import tempfile
import unittest
from pathlib import Path
from typing import Optional
from unittest.mock import patch
from types import SimpleNamespace

from fastapi import Depends, FastAPI, File, Header, HTTPException, Request, UploadFile
from fastapi.testclient import TestClient
from pydantic import BaseModel, Field

import audit_log
import auth
import sessions
import settings_store


class SuperadminConsoleTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        users_file = self.root / "users.json"
        users_file.write_text(json.dumps({"users": [
            {"username": "boss", "password": auth._hash_password("boss-pass-1"), "full_name": "Boss", "role": "admin", "permissions": []},
            {"username": "tech", "password": auth._hash_password("tech-pass-1"), "full_name": "Tech One", "role": "user", "permissions": []},
        ]}), encoding="utf-8")
        (self.root / "Logo").mkdir()
        self.set_values = []
        for patcher in (patch.object(auth, "USERS_FILE", users_file), patch.object(audit_log, "append"),
                        patch.object(settings_store, "SETTINGS_FILE", self.root / "site_settings.json")):
            patcher.start()
            self.addCleanup(patcher.stop)

        class AdminActionResponse(BaseModel):
            success: bool
            message: str

        tree = ast.parse(Path(__file__).with_name("rag_server.py").read_text(encoding="utf-8"))
        names = {"get_current_session", "require_permission", "require_superadmin", "require_superadmin_console", "SuperadminUserUpdateRequest",
                 "AdminUserActionRequest", "superadmin_update_user", "admin_delete_user", "_is_last_admin", "_account_policy", "BRANDING_DIR",
                 "_LOGO_ALLOWED_EXTENSIONS", "_LOGO_MAX_BYTES", "superadmin_branding_logo", "_versioned_logo_path"}
        nodes = [node for node in tree.body
                 if getattr(node, "name", None) in names
                 or (isinstance(node, ast.Assign) and any(getattr(t, "id", None) in names for t in node.targets))]
        app = FastAPI()
        self.ns = {"app": app, "BaseModel": BaseModel, "Field": Field, "Optional": Optional, "Depends": Depends,
                   "Header": Header, "HTTPException": HTTPException, "Request": Request, "File": File, "UploadFile": UploadFile, "Path": Path,
                   "sessions": sessions, "audit_log": audit_log, "settings_store": settings_store, "PROJECT_ROOT": self.root, "BRANDING_DIR": self.root / "Logo", "auth": auth,
                   'storage':SimpleNamespace(path=lambda key:self.root/'Logo'),
                   "list_users": auth.list_users, "update_user_account": auth.update_user_account,
                   "delete_user": auth.delete_user, "AdminActionResponse": AdminActionResponse}
        exec(compile(ast.Module(body=nodes, type_ignores=[]), "rag_server.py", "exec"), self.ns)
        self.client = TestClient(app, raise_server_exceptions=False)
        self.addCleanup(self.client.close)
        token, _ = sessions.create_session("superadmin", "superadmin", [])
        self.addCleanup(sessions.invalidate_session, token)
        self.headers = {"Authorization": "Bearer " + token}

    def update(self, **body):
        payload = {"target_username": "tech", "full_name": "Tech One", "role": "user", "permissions": [], "password": "", **body}
        return self.client.post("/superadmin/users/update", json=payload, headers=self.headers).json()

    def test_ship_superadmin_console_access_stays_separate_from_platform_lifecycle(self):
        self.assertEqual(self.ns["require_superadmin_console"]({"role": "ship_superadmin"})["role"], "ship_superadmin")
        self.assertEqual(self.ns["require_superadmin_console"]({"role": "superadmin"})["role"], "superadmin")
        with self.assertRaises(HTTPException):
            self.ns["require_superadmin_console"]({"role": "admin"})
        with self.assertRaises(HTTPException):
            self.ns["require_superadmin"]({"role": "ship_superadmin"})

    # ---- Settings limits
    def test_number_settings_enforce_their_limits_and_whole_numbers(self):
        for key, bad in [("lockout_threshold", 0), ("lockout_threshold", 2.5), ("validation_confidence_threshold", 1.5),
                         ("rag_top_k", -3), ("session_ttl_hours", "abc"), ("conversation_memory_max_turns", float("nan"))]:
            with self.assertRaises(ValueError, msg=(key, bad)):
                settings_store.set_values({key: bad})
        self.assertFalse((self.root / "site_settings.json").exists(), "Nothing is written when a value is refused")
        changed, _ = settings_store.set_values({"lockout_threshold": 6, "validation_confidence_threshold": 0.2})
        self.assertEqual(sorted(changed), ["lockout_threshold", "validation_confidence_threshold"])
        self.assertEqual(settings_store.get("lockout_threshold"), 6)

    def test_every_number_setting_has_limits_and_its_default_passes(self):
        for field in settings_store.schema():
            if field["type"] == "number":
                self.assertIn("min", field, field["key"])
                self.assertIn("max", field, field["key"])
                settings_store._coerce(field, field["default"])

    # ---- Accounts
    def test_last_administrator_cannot_be_removed_or_demoted(self):
        removed = self.client.post("/admin/users/delete", json={"target_username": "boss"}, headers=self.headers).json()
        self.assertFalse(removed["success"])
        self.assertEqual(removed["message"], "The last administrator cannot be removed")
        demoted = self.update(target_username="boss", full_name="Boss", role="user")
        self.assertFalse(demoted["success"])
        self.assertEqual(auth._load_users()[0]["role"], "admin")
        # With a second administrator, either one may go.
        self.assertTrue(self.update(role="admin")["success"])
        self.assertTrue(self.client.post("/admin/users/delete", json={"target_username": "boss"}, headers=self.headers).json()["success"])

    def test_technicians_can_still_be_removed(self):
        self.assertTrue(self.client.post("/admin/users/delete", json={"target_username": "tech"}, headers=self.headers).json()["success"])

    def test_password_reset_needs_eight_characters_and_blank_keeps_it(self):
        self.assertFalse(self.update(password="short1")["success"])
        self.assertTrue(auth.verify_login("tech", "tech-pass-1").success)
        self.assertTrue(self.update(password="")["success"])
        self.assertTrue(auth.verify_login("tech", "tech-pass-1").success)
        self.assertTrue(self.update(password="new-pass-123")["success"])
        self.assertTrue(auth.verify_login("tech", "new-pass-123").success)

    def test_only_the_superadmin_uses_the_superadmin_editor(self):
        token, _ = sessions.create_session("boss", "admin", [])
        self.addCleanup(sessions.invalidate_session, token)
        response = self.client.post("/superadmin/users/update", headers={"Authorization": "Bearer " + token},
                                    json={"target_username": "tech", "full_name": "x", "role": "user", "permissions": [], "password": ""})
        self.assertEqual(response.status_code, 403)

    # ---- Logo
    def test_logo_over_two_megabytes_is_refused_and_a_small_one_saved(self):
        with patch.object(settings_store, "set_values") as set_values:
            big = self.client.post("/superadmin/branding/logo", headers=self.headers,
                                   files={"logo_file": ("logo.png", b"\x89PNG" + b"0" * (2 * 1024 * 1024))})
            self.assertEqual(big.status_code, 400)
            self.assertEqual(big.json()["detail"], "The logo is larger than 2 MB")
            self.assertFalse((self.root / "Logo" / "CustomLogo.png").exists())
            small = self.client.post("/superadmin/branding/logo", headers=self.headers, files={"logo_file": ("logo.png", b"\x89PNG small")})
            self.assertEqual(small.status_code, 200, small.text)
            self.assertTrue(small.json()["logo_path"].startswith("/static/branding/CustomLogo.png?v="))
            set_values.assert_called_once_with({"logo_path": "/static/branding/CustomLogo.png"})


if __name__ == "__main__":
    unittest.main()
