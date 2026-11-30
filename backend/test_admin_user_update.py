"""HTTP authorization and storage for the Admin page's account editing
(/admin/users/update). Uses a temporary users file; no AI weights loaded."""
import ast
import json
import tempfile
import unittest
from pathlib import Path
from typing import Optional
from unittest.mock import patch

from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.testclient import TestClient
from pydantic import BaseModel, Field

import audit_log
import auth
import sessions


class AdminUserUpdateTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        users_file = Path(self.folder.name) / "users.json"
        users_file.write_text(json.dumps({"users": [
            {"username": "boss", "password": auth._hash_password("boss-pass-1"), "full_name": "Boss", "role": "admin", "permissions": []},
            {"username": "tech", "password": auth._hash_password("tech-pass-1"), "full_name": "Tech One", "role": "user", "permissions": ["logbook.write"]},
            {"username": "delegate", "password": auth._hash_password("delegate-1"), "full_name": "Delegate", "role": "user", "permissions": ["users.manage"]},
        ]}), encoding="utf-8")
        for patcher in (patch.object(auth, "USERS_FILE", users_file), patch.object(audit_log, "append")):
            patcher.start()
            self.addCleanup(patcher.stop)

        # Compile the real route and its auth dependencies from rag_server.py.
        class AdminActionResponse(BaseModel):
            success: bool
            message: str
        tree = ast.parse(Path(__file__).with_name("rag_server.py").read_text(encoding="utf-8"))
        names = {"get_current_session", "require_permission", "AdminUserUpdateRequest", "admin_update_user", "_account_policy"}
        nodes = [node for node in tree.body if getattr(node, "name", None) in names]
        app = FastAPI()
        ns = {"app": app, "BaseModel": BaseModel, "Field": Field, "Optional": Optional, "Depends": Depends,
              "Header": Header, "HTTPException": HTTPException, "sessions": sessions, "audit_log": audit_log, "auth": auth,
              "list_users": auth.list_users, "update_user_account": auth.update_user_account,
              "AdminActionResponse": AdminActionResponse}
        exec(compile(ast.Module(body=nodes, type_ignores=[]), "rag_server.py", "exec"), ns)
        self.client = TestClient(app, raise_server_exceptions=False)
        self.addCleanup(self.client.close)
        self.headers = {}
        for user, role, permissions in [("boss", "admin", []), ("delegate", "user", ["users.manage"]), ("tech", "user", ["logbook.write"])]:
            token, _ = sessions.create_session(user, role, permissions)
            self.headers[user] = {"Authorization": "Bearer " + token}
            self.addCleanup(sessions.invalidate_session, token)

    def update(self, actor, **body):
        payload = {"target_username": "tech", "full_name": "Tech One", "role": "user", "permissions": ["logbook.write"], **body}
        return self.client.post("/admin/users/update", json=payload, headers=self.headers[actor])

    def stored(self, username):
        return next(u for u in auth._load_users() if u["username"] == username)

    def test_admin_edits_name_permissions_and_password(self):
        response = self.update("boss", full_name="Tech Renamed", permissions=["documents.manage"], password="new-pass-123")
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["success"])
        user = self.stored("tech")
        self.assertEqual(user["full_name"], "Tech Renamed")
        self.assertEqual(user["permissions"], ["documents.manage"])
        self.assertTrue(auth.verify_login("tech", "new-pass-123").success)

    def test_blank_password_keeps_the_current_one(self):
        self.assertTrue(self.update("boss", full_name="Tech Two", password="").json()["success"])
        self.assertTrue(auth.verify_login("tech", "tech-pass-1").success)

    def test_short_password_is_refused(self):
        response = self.update("boss", password="short")
        self.assertFalse(response.json()["success"])
        self.assertTrue(auth.verify_login("tech", "tech-pass-1").success)

    def test_administrator_accounts_are_protected(self):
        response = self.update("boss", target_username="boss", full_name="Changed", role="user")
        self.assertEqual(response.status_code, 403)
        self.assertEqual(self.stored("boss")["role"], "admin")

    def test_only_an_administrator_grants_the_administrator_role(self):
        self.assertEqual(self.update("delegate", role="admin").status_code, 403)
        self.assertEqual(self.stored("tech")["role"], "user")
        self.assertTrue(self.update("delegate", full_name="Tech By Delegate").json()["success"])
        self.assertTrue(self.update("boss", role="admin").json()["success"])
        self.assertEqual(self.stored("tech")["role"], "admin")

    def test_accounts_without_users_manage_cannot_edit(self):
        self.assertEqual(self.update("tech", full_name="Self Promoted").status_code, 403)
        self.assertEqual(self.client.post("/admin/users/update", json={"target_username": "tech", "full_name": "X"}).status_code, 401)

    def test_unknown_account(self):
        self.assertFalse(self.update("boss", target_username="nobody").json()["success"])


if __name__ == "__main__":
    unittest.main()
