"""Picture library uploads: named pictures into a manual or a new topic, real
file-type checks, admin-only access. Temporary folders only; no AI weights."""
import ast
import tempfile
import unittest
from pathlib import Path
from typing import Optional
from unittest.mock import patch

from fastapi import Depends, FastAPI, File, Form, Header, HTTPException, UploadFile
from fastapi.testclient import TestClient

import audit_log
import reference_gallery as gallery
import sessions

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32
JPG = b"\xff\xd8\xff\xe0" + b"\x00" * 32
WEBP = b"RIFF\x24\x00\x00\x00WEBPVP8 " + b"\x00" * 24


class ReferencePicturesTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.base = Path(folder.name)
        self.images = self.base / "Processed_Dataset" / "images"
        manual = self.images / "3D_ASR_SSB_images"
        manual.mkdir(parents=True)
        (manual / "Antenna_view.png").write_bytes(PNG)
        for name, value in [("BASE_DIR", self.base), ("IMAGES_ROOT", self.images)]:
            patcher = patch.object(gallery, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.addCleanup(self.restore_index)
        gallery._CATEGORIES, gallery._IMAGES_BY_CATEGORY = gallery._build_index()
        audit = patch.object(audit_log, "append")
        audit.start()
        self.addCleanup(audit.stop)

        tree = ast.parse(Path(__file__).with_name("rag_server.py").read_text(encoding="utf-8"))
        names = {"get_current_session", "require_admin_role", "reference_gallery_categories",
                 "reference_gallery_images", "reference_gallery_images_upload"}
        nodes = [node for node in tree.body if getattr(node, "name", None) in names]
        app = FastAPI()
        ns = {"app": app, "Optional": Optional, "Depends": Depends, "Header": Header, "HTTPException": HTTPException,
              "File": File, "Form": Form, "UploadFile": UploadFile, "Path": Path, "json": __import__("json"),
              "sessions": sessions, "reference_gallery": gallery, "audit_log": audit_log}
        exec(compile(ast.Module(body=nodes, type_ignores=[]), "rag_server.py", "exec"), ns)
        self.client = TestClient(app, raise_server_exceptions=False)
        self.addCleanup(self.client.close)
        self.headers = {}
        for user, role, permissions in [("boss", "admin", []), ("super", "superadmin", []), ("librarian", "user", ["documents.manage"]), ("tech", "user", [])]:
            token, _ = sessions.create_session(user, role, permissions)
            self.headers[user] = {"Authorization": "Bearer " + token}
            self.addCleanup(sessions.invalidate_session, token)

    @staticmethod
    def restore_index():
        gallery._CATEGORIES, gallery._IMAGES_BY_CATEGORY = gallery._build_index()

    def upload(self, user="boss", files=None, names=None, **form):
        files = files or [("a.png", PNG), ("b.jpg", JPG)]
        data = {"names": __import__("json").dumps(names if names is not None else ["Front panel", "Rear panel"]), **form}
        return self.client.post("/reference/gallery/images/upload", headers=self.headers.get(user, {}), data=data,
                                files=[("files", (name, content)) for name, content in files])

    def test_pictures_are_added_to_a_manual_with_their_names(self):
        response = self.upload(category="3D_ASR_SSB_images")
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["message"], "2 pictures added to 3D ASR SSB")
        names = [image["name"] for image in self.client.get("/reference/gallery/images", params={"category": "3D_ASR_SSB_images"}).json()["images"]]
        self.assertEqual(names, ["Antenna view", "Front panel", "Rear panel"])
        self.assertEqual(self.client.get("/reference/gallery/categories").json()["categories"][0]["count"], 3)
        # The same name again never overwrites the first picture.
        self.upload(category="3D_ASR_SSB_images", files=[("c.png", PNG)], names=["Front panel"])
        self.assertTrue((self.images / "3D_ASR_SSB_images" / "Front panel (2).png").is_file())

    def test_a_new_manual_or_topic_is_created_and_reused_by_name(self):
        response = self.upload(new_category="Cooling unit", files=[("x.webp", WEBP)], names=["Pump"])
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual((response.json()["category"], response.json()["label"]), ("Cooling_unit_images", "Cooling unit"))
        self.assertTrue((self.images / "Cooling_unit_images" / "Pump.webp").is_file())
        again = self.upload(new_category="COOLING UNIT", files=[("y.png", PNG)], names=["Valve"])
        self.assertEqual(again.json()["category"], "Cooling_unit_images")
        labels = [c["label"] for c in self.client.get("/reference/gallery/categories").json()["categories"]]
        self.assertEqual(labels, ["3D ASR SSB", "Cooling unit"])

    def test_only_administrators_can_add_pictures(self):
        for user in ["librarian", "tech"]:
            self.assertEqual(self.upload(user, category="3D_ASR_SSB_images").status_code, 403)
        self.assertEqual(self.upload("nobody", category="3D_ASR_SSB_images").status_code, 401)
        self.assertEqual(self.upload("super", category="3D_ASR_SSB_images").status_code, 200)

    def test_bad_files_names_and_folders_are_rejected_before_anything_is_written(self):
        before = set(self.images.rglob("*"))
        cases = [
            dict(category="3D_ASR_SSB_images", files=[("a.png", PNG), ("evil.png", b"MZ not an image")]),
            dict(category="3D_ASR_SSB_images", files=[("a.png", PNG)], names=["../../.."]),
            dict(category="Missing_images"),
            dict(new_category="   "),
            dict(category="3D_ASR_SSB_images", files=[(f"{i}.png", PNG) for i in range(21)], names=[str(i) for i in range(21)]),
        ]
        for case in cases:
            self.assertIn(self.upload(**case).status_code, (404, 422), case)
        self.assertEqual(set(self.images.rglob("*")), before)
        # An empty name falls back to the file name.
        self.assertEqual(self.upload(category="3D_ASR_SSB_images", files=[("Side_view.png", PNG)], names=[""]).status_code, 200)
        self.assertTrue((self.images / "3D_ASR_SSB_images" / "Side view.png").is_file())


if __name__ == "__main__":
    unittest.main()
