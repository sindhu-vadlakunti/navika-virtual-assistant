"""Documents library: real sizes / missing files in the list, renaming, and the
documents.manage permission on rename and delete. Temporary files only; no AI
weights are loaded."""
import ast
import json
import tempfile
import unittest
from pathlib import Path
from typing import Optional
from unittest.mock import patch
from types import SimpleNamespace

from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.testclient import TestClient
from pydantic import BaseModel

import documents
import audit_log
import runtime_security
import sessions
import settings_store


class DocumentsLibraryTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        self.upload_dir = root / "uploads"
        self.upload_dir.mkdir()
        (self.upload_dir / "1_100.pdf").write_bytes(b"x" * 2048)
        docs_file = root / "documents.json"
        docs_file.write_text(json.dumps({"next_id": 3, "files": [
            {"id": 1, "name": "Manual 0 (unidentified -- please rename)", "url": "/static/uploaded_documents/1_100.pdf", "type": "pdf", "uploaded_at": "2026-09-05 10:12"},
            {"id": 2, "name": "Gone manual", "url": "/static/uploaded_documents/2_100.pdf", "type": "pdf", "uploaded_at": "2026-09-06 10:12"},
        ]}), encoding="utf-8")
        (root / "Consolidated_Faults.xlsx").write_bytes(b"y" * 100)
        real_get = settings_store.get
        for patcher in (patch.object(documents, "DOCUMENTS_FILE", docs_file), patch.object(documents, "UPLOAD_DIR", self.upload_dir),
                        patch.object(documents, "list_default_documents", return_value=[]),
                        patch.object(settings_store, "get", lambda key: ".pdf,.mp4" if key == "document_allowed_extensions" else real_get(key))):
            patcher.start()
            self.addCleanup(patcher.stop)

        class AdminActionResponse(BaseModel):
            success: bool
            message: str

        tree = ast.parse(Path(__file__).with_name("rag_server.py").read_text(encoding="utf-8"))
        names = {"get_current_session", "require_permission", "DocumentRenameRequest", "DocumentDeleteRequest",
                 "documents_list", "documents_rename", "documents_delete"}
        nodes = [node for node in tree.body if getattr(node, "name", None) in names]
        app = FastAPI()
        ns = {"app": app, "BaseModel": BaseModel, "Optional": Optional, "Depends": Depends, "Header": Header,
              "HTTPException": HTTPException, "Request": Request, "sessions": sessions, "documents": documents,
              "runtime_security": runtime_security,
              "AdminActionResponse": AdminActionResponse, "DATA_DIR": root, "audit_log": audit_log,
              'storage': SimpleNamespace(path=lambda key: root / 'Consolidated_Faults.xlsx')}
        exec(compile(ast.Module(body=nodes, type_ignores=[]), "rag_server.py", "exec"), ns)
        self.client = TestClient(app, raise_server_exceptions=False)
        self.addCleanup(self.client.close)
        audit_patch = patch.object(audit_log, "append")
        audit_patch.start()
        self.addCleanup(audit_patch.stop)
        self.headers = {}
        for user, role, permissions in [("boss", "admin", []), ("librarian", "user", ["documents.manage"]), ("tech", "user", ["logbook.write"])]:
            token, _ = sessions.create_session(user, role, permissions)
            self.headers[user] = {"Authorization": "Bearer " + token}
            self.addCleanup(sessions.invalidate_session, token)

    def test_list_reports_real_size_missing_files_and_allowed_types(self):
        data = self.client.get("/documents").json()
        files = {f.get("id", "fixed"): f for f in data["files"]}
        self.assertEqual(files["fixed"]["size_bytes"], 100)
        self.assertEqual((files[1]["size_bytes"], files[1]["missing"]), (2048, False))
        self.assertEqual((files[2]["size_bytes"], files[2]["missing"]), (None, True))
        self.assertEqual(data["allowed_extensions"], [".mp4", ".pdf"])

    def test_rename_needs_documents_permission(self):
        body = {"id": 1, "name": "Antenna Drive Unit Manual"}
        self.assertEqual(self.client.post("/documents/rename", json=body).status_code, 401)
        self.assertEqual(self.client.post("/documents/rename", json=body, headers=self.headers["tech"]).status_code, 403)
        response = self.client.post("/documents/rename", json=body, headers=self.headers["librarian"]).json()
        self.assertEqual(response, {"success": True, "message": "Title saved: Antenna Drive Unit Manual"})
        stored = json.loads(documents.DOCUMENTS_FILE.read_text(encoding="utf-8"))["files"][0]
        self.assertEqual((stored["name"], stored["renamed_by"], stored["url"]), ("Antenna Drive Unit Manual", "librarian", "/static/uploaded_documents/1_100.pdf"))

    def test_rename_rules(self):
        rename = lambda **b: self.client.post("/documents/rename", json={"id": 1, "name": "X", **b}, headers=self.headers["boss"]).json()
        self.assertEqual(rename(name="   "), {"success": False, "message": "Enter a title"})
        self.assertFalse(rename(name="a" * 201)["success"])
        self.assertEqual(rename(id=99)["message"], "Document not found")
        self.assertEqual(rename(name="  Two   spaces  ")["message"], "Title saved: Two spaces")

    def test_delete_needs_documents_permission(self):
        self.assertEqual(self.client.post("/documents/delete", json={"id": 1}, headers=self.headers["tech"]).status_code, 403)
        self.assertTrue(self.client.post("/documents/delete", json={"id": 1}, headers=self.headers["boss"]).json()["success"])
        self.assertFalse((self.upload_dir / "1_100.pdf").exists())


if __name__ == "__main__":
    unittest.main()
