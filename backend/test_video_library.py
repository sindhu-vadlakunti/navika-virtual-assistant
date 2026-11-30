"""Real file/metadata storage and HTTP authorization; no AI weights loaded."""
import ast
import json
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Optional
from unittest.mock import Mock, patch

from fastapi import Depends, FastAPI, File, Form, Header, HTTPException, Request, UploadFile
from fastapi.testclient import TestClient
from pydantic import BaseModel

import reference_videos as videos
import runtime_security
import sessions
from starlette.concurrency import run_in_threadpool
from file_safety import copy_upload
import video_api


class VideoLibraryTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.root = Path(self.folder.name)
        self.patchers = [patch.object(videos, "VIDEOS_ROOT", self.root / "videos"),
                         patch.object(videos, "METADATA_FILE", self.root / "video_library.json"),
                         patch.object(videos, "THUMBNAILS_ROOT", self.root / "thumbnails"),
                         patch.object(video_api.audit_log, "append")]
        for patcher in self.patchers:
            patcher.start()
        videos.VIDEOS_ROOT.mkdir()
        self.a = self.media("Main Engine Cooling System Inspection.mp4")
        self.b = self.media("Cooling Water Troubleshooting.webm")
        self.c = self.media("Radio Inspection.mp4")
        self.legacy = self.media("AAG/UPS startup.mp4")
        videos.refresh_index()
        self.id_a, self.id_b, self.id_c = map(videos.id_for_path, [self.a, self.b, self.c])

        # Compile existing real upload/read/auth routes without starting AI models.
        class AdminActionResponse(BaseModel):
            success: bool
            message: str
        tree = ast.parse(Path(__file__).with_name("rag_server.py").read_text(encoding="utf-8"))
        names = {"get_current_session", "require_admin_role", "optional_assistant_session",
                 "reference_gallery_videos", "reference_gallery_video_upload", "screen_recording_upload"}
        nodes = [node for node in tree.body if getattr(node, "name", None) in names]
        app = FastAPI()
        self.ns = {**globals(), "app": app, "reference_videos": videos, "runtime_security": runtime_security, "re": __import__("re"), "time": __import__("time"),
                   "audit_log": video_api.audit_log, "AdminActionResponse": AdminActionResponse}
        exec(compile(ast.Module(body=nodes, type_ignores=[]), "rag_server.py", "exec"), self.ns)
        app.include_router(video_api.create_router(self.ns["get_current_session"], self.ns["require_admin_role"], self.ns["optional_assistant_session"]))
        self.client = TestClient(app, raise_server_exceptions=False)
        self.headers = {}
        for user, role, permissions in [("reader", "user", []), ("delegate", "user", ["documents.manage"]),
                                        ("admin", "admin", []), ("super", "superadmin", [])]:
            token, _ = sessions.create_session(user, role, permissions)
            self.headers[user] = {"Authorization": "Bearer " + token}
            self.addCleanup(sessions.invalidate_session, token)

    def tearDown(self):
        self.client.close()
        for patcher in reversed(self.patchers):
            patcher.stop()
        videos.refresh_index()  # Restore the actual library cache after isolated tests.
        self.folder.cleanup()

    def media(self, relative):
        path = videos.VIDEOS_ROOT / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"unchanged-video-content")
        return path

    def edit(self, video_id=None, user="admin", **metadata):
        return self.client.patch("/reference/gallery/videos/" + (video_id or self.id_a),
                                 headers=self.headers[user], json={"name": "Main Engine Cooling System Inspection",
                                 "description": "Check pressure and visible leakage", "tags": ["Cooling System", "Inspection", "Maintenance"], **metadata})

    def recommend(self, query, user="reader"):
        response = self.client.post("/reference/gallery/videos/recommendations", headers=self.headers[user], json={"query": query})
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()["videos"]

    def test_replacement_metadata_failure_preserves_original_for_both_extensions(self):
        original = self.a.read_bytes()
        for suffix in (".mp4", ".webm"):
            with patch.object(videos, "_save", side_effect=OSError("disk full")):
                with self.assertRaises(OSError):
                    videos.replace_video_file(self.id_a, suffix, lambda target: target.write_bytes(b"replacement"))
            self.assertEqual(self.a.read_bytes(), original)
            self.assertEqual(videos.get_video(self.id_a)["id"], self.id_a)
        self.assertFalse(self.a.with_suffix(".webm").exists())

    def test_legacy_files_keep_names_urls_categories_and_edit_without_reupload(self):
        before = {video["id"]: video for video in videos.list_videos()}
        self.assertEqual(before[videos.id_for_path(self.legacy)]["subsystem"], "AAG")
        self.assertEqual(before[self.id_a]["tags"], [])
        content, files = self.a.read_bytes(), set(videos.VIDEOS_ROOT.rglob("*"))
        response = self.edit()
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["video"]["id"], self.id_a)
        self.assertEqual(response.json()["video"]["url"], before[self.id_a]["url"])
        self.assertEqual(self.a.read_bytes(), content)
        self.assertEqual(set(videos.VIDEOS_ROOT.rglob("*")), files)
        videos.refresh_index()
        self.assertEqual(len(videos.get_video(self.id_a)["tags"]), 3)
        stored = json.loads(videos.METADATA_FILE.read_text())
        self.assertEqual(len(stored["videos"]), 1)
        self.assertIsInstance(stored["videos"][self.id_a]["tag_ids"], list)

    def test_tag_normalization_reuse_and_relationships(self):
        self.edit(tags=["  Cooling   System ", "cooling system", "COOLING SYSTEM", "Inspection"])
        self.edit(self.id_b, name="Cooling Water Troubleshooting", tags=["cooling system"])
        a, b = videos.get_video(self.id_a), videos.get_video(self.id_b)
        self.assertEqual(len(a["tags"]), 2)
        self.assertEqual(a["tags"][0]["id"], b["tags"][0]["id"])
        self.assertEqual(a["tags"][0]["name"], "Cooling System")
        tags = videos.list_tags({"role": "admin"})
        self.assertEqual(next(tag["video_count"] for tag in tags if tag["name"] == "Cooling System"), 2)
        existing = self.client.post("/reference/gallery/video-tags", headers=self.headers["admin"], json={"name": "COOLING SYSTEM"})
        self.assertEqual(existing.json()["tag"]["id"], a["tags"][0]["id"])

    def test_tag_rename_updates_all_relationships_and_search_index(self):
        self.edit(tags=["Cooling System"])
        self.edit(self.id_b, tags=["Cooling System"])
        key = videos.get_video(self.id_a)["tags"][0]["id"]
        response = self.client.patch("/reference/gallery/video-tags/" + key, headers=self.headers["super"], json={"name": "Seawater Circuit"})
        self.assertEqual(response.status_code, 200)
        for video_id in [self.id_a, self.id_b]:
            self.assertEqual(videos.get_video(video_id)["tags"], [{"id": key, "name": "Seawater Circuit"}])
        self.assertEqual(len(self.recommend("Seawater circuit")), 2)
        self.assertEqual(len(videos.list_videos("seawater")), 2)

    def test_only_unused_tags_can_be_removed_and_names_cannot_collide(self):
        self.edit(tags=["Cooling System", "Inspection"])
        tag = videos.get_video(self.id_a)["tags"][0]
        route = "/reference/gallery/video-tags/" + tag["id"]
        self.assertEqual(self.client.delete(route, headers=self.headers["admin"]).status_code, 422)
        self.assertEqual(self.client.patch(route, headers=self.headers["admin"], json={"name": "INSPECTION"}).status_code, 422)
        self.edit(tags=[])
        self.assertEqual(self.client.delete(route, headers=self.headers["admin"]).status_code, 200)
        self.assertEqual(self.client.delete(route, headers=self.headers["admin"]).status_code, 404)
        videos.refresh_index()
        self.assertNotIn(tag["id"], [tag["id"] for tag in videos.list_tags({"role": "admin"})])

    def test_reads_stay_shared_but_mutations_enforce_existing_admin_roles(self):
        self.assertEqual(self.client.get("/reference/gallery/videos").status_code, 200)
        self.assertEqual(self.client.get("/reference/gallery/videos/" + self.id_a).status_code, 200)
        for user in ["reader", "delegate"]:
            self.assertEqual(self.edit(user=user).status_code, 403)
            self.assertEqual(self.client.post("/reference/gallery/video-tags", headers=self.headers[user], json={"name": "Blocked"}).status_code, 403)
            self.assertEqual(self.client.patch("/reference/gallery/video-tags/unknown", headers=self.headers[user], json={"name": "Blocked"}).status_code, 403)
            self.assertEqual(self.client.delete("/reference/gallery/video-tags/unknown", headers=self.headers[user]).status_code, 403)
            self.assertEqual(self.client.post("/reference/gallery/videos/upload", headers=self.headers[user], data={"display_name": "Blocked"}, files={"video_file": ("clip.mp4", b"media")}).status_code, 403)
        self.assertEqual(self.edit(user="super").status_code, 200)
        self.assertFalse((videos.VIDEOS_ROOT / "Blocked.mp4").exists())

    def test_missing_expired_and_invalid_sessions_cannot_mutate_or_recommend(self):
        for headers in [{}, {"Authorization": "Bearer invalid"}]:
            self.assertEqual(self.client.patch("/reference/gallery/videos/" + self.id_a, headers=headers, json={"name": "Blocked"}).status_code, 401)
            self.assertEqual(self.client.post("/reference/gallery/videos/recommendations", headers=headers, json={"query": "cooling"}).status_code, 401)
        self.assertEqual(self.client.get("/reference/gallery/videos", headers={"Authorization": "Bearer invalid"}).status_code, 401)
        sessions.invalidate_session(self.headers["reader"]["Authorization"].split()[1])
        self.assertEqual(self.client.post("/reference/gallery/videos/recommendations", headers=self.headers["reader"], json={"query": "cooling"}).status_code, 401)

    def test_upload_saves_tags_description_and_title_and_old_upload_still_works(self):
        for user in ["admin", "super"]:
            response = self.client.post("/reference/gallery/videos/upload", headers=self.headers[user],
                                       data={"display_name": "New video " + user, "tags": '["Cooling System", "cooling system"]', "description": "Inspect the pump"},
                                       files={"video_file": ("video.webm", b"media")})
            self.assertEqual(response.status_code, 200, response.text)
            video = videos.list_videos("New video " + user)[0]
            self.assertEqual(len(video["tags"]), 1)
            self.assertEqual(video["description"], "Inspect the pump")
        response = self.client.post("/reference/gallery/videos/upload", headers=self.headers["admin"], data={"display_name": "Legacy uploader"}, files={"video_file": ("clip.mp4", b"media")})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(videos.list_videos("Legacy uploader")[0]["tags"], [])

    def test_invalid_metadata_and_uploads_are_rejected_without_orphan_media(self):
        before = set(videos.VIDEOS_ROOT.rglob("*"))
        for data in [{"name": " "}, {"tags": [" "]}, {"tags": ["x" * 61]}, {"tags": [str(i) for i in range(21)]}, {"description": "x" * 2001}]:
            self.assertEqual(self.edit(**data).status_code, 422)
        for tags in ['not-json', '"a,b"', '{"tags":[]}', '[" "]']:
            response = self.client.post("/reference/gallery/videos/upload", headers=self.headers["admin"], data={"display_name": "Invalid", "tags": tags}, files={"video_file": ("clip.mp4", b"media")})
            self.assertEqual(response.status_code, 422, response.text)
        self.assertEqual(self.client.post("/reference/gallery/videos/upload", headers=self.headers["admin"], data={"display_name": "Invalid"}, files={"video_file": ("clip.exe", b"media")}).status_code, 400)
        self.assertEqual(set(videos.VIDEOS_ROOT.rglob("*")), before)

    def test_search_description_tags_category_and_multiple_tag_intersection(self):
        self.edit()
        self.edit(self.id_b, name="Cooling Water Troubleshooting", description="Valve temperature", tags=["Cooling System", "Troubleshooting"])
        self.assertEqual(len(videos.list_videos("visible leakage")), 1)
        self.assertEqual(len(videos.list_videos("maintenance")), 1)
        self.assertEqual(len(videos.list_videos("AAG")), 1)
        tag_ids = [tag["id"] for tag in videos.get_video(self.id_a)["tags"]][:2]
        response = self.client.get("/reference/gallery/videos", headers=self.headers["reader"], params={"tags": ",".join(tag_ids)})
        self.assertEqual([video["id"] for video in response.json()["videos"]], [self.id_a])
        self.assertEqual(videos.list_videos(tag_ids=["unknown"]), [])

    def test_ranking_multiple_tags_title_description_and_no_random_results(self):
        self.edit()
        self.edit(self.id_b, name="Cooling Water Troubleshooting", description="Cooling circuit faults", tags=["Cooling System"])
        self.edit(self.id_c, name="Radio Inspection", description="Antenna alignment", tags=["Inspection", "Maintenance"])
        result = self.recommend("How do I inspect the main engine cooling system?")
        self.assertEqual(result[0]["id"], self.id_a)
        self.assertIn(self.id_b, [video["id"] for video in result])
        self.assertNotIn(self.id_c, [video["id"] for video in result])
        self.assertEqual(self.recommend("What is the galactic birthday calendar?"), [])
        self.assertEqual(self.recommend("How do I inspect oxygen cylinders?"), [])
        self.assertEqual(videos.recommend("please help me"), [])

    def test_tagless_title_and_description_matching_and_top_three_cap(self):
        self.assertEqual(self.recommend("UPS startup")[0]["id"], videos.id_for_path(self.legacy))
        self.edit(self.id_c, name="Reference", description="Hydraulic accumulator pressure test", tags=[])
        self.assertEqual(self.recommend("hydraulic accumulator")[0]["id"], self.id_c)
        self.assertEqual(self.recommend("hydraulic"), [])  # One weak description token is insufficient.
        for i in range(6):
            self.media(f"Cooling circuit {i}.mp4")
        videos.refresh_index()
        self.assertEqual(len(self.recommend("cooling")), 3)
        with patch.object(videos, "refresh_index", side_effect=AssertionError("No directory walks during queries")):
            self.recommend("cooling")

    def test_access_boundary_precedes_search_and_covers_id_resolution_and_tags(self):
        self.edit(tags=["Cooling System", "Private topic"])
        self.edit(self.id_b, name="Cooling Water Troubleshooting", tags=["Cooling System"])
        session = sessions.get_session(self.headers["reader"]["Authorization"].split()[1])
        # Current production library is shared. Exercise the common boundary
        # with a denied subset to ensure candidate search cannot bypass it.
        with patch.object(videos, "accessible_ids", return_value={self.id_b}) as access:
            self.assertEqual([video["id"] for video in self.recommend("cooling system")], [self.id_b])
            access.assert_called_with(session)
            self.assertEqual(self.client.get("/reference/gallery/videos/" + self.id_a, headers=self.headers["reader"]).status_code, 404)
            self.assertEqual(self.client.get("/reference/gallery/videos/" + self.id_a + "/thumbnail", headers=self.headers["reader"]).status_code, 404)
            self.assertEqual([video["id"] for video in videos.list_videos(session=session)], [self.id_b])
            self.assertNotIn("Private topic", [tag["name"] for tag in videos.list_tags(session)])
            resolved = self.client.post("/reference/gallery/videos/resolve", headers=self.headers["reader"], json={"ids": [self.id_a, self.id_b]}).json()
            self.assertEqual([video["id"] for video in resolved["videos"]], [self.id_b])

    def test_deleted_unindexed_and_outside_collection_files_never_recommend(self):
        self.a.unlink()
        self.assertNotIn(self.id_a, [video["id"] for video in self.recommend("cooling")])
        self.assertEqual(self.client.get("/reference/gallery/videos/" + self.id_a).status_code, 404)
        self.assertEqual(self.edit().status_code, 404)
        (self.root / "Secret cooling.mp4").write_bytes(b"media")
        self.assertEqual(self.recommend("secret"), [])
        for path in videos.VIDEOS_ROOT.rglob("*"):
            if path.is_file(): path.unlink()
        videos.refresh_index()
        self.assertEqual(videos.list_videos(), [])
        self.assertEqual(self.recommend("cooling"), [])

    def test_atomic_failure_keeps_previous_metadata_and_concurrent_tags_reuse(self):
        self.edit(tags=["Cooling System"])
        before = videos.METADATA_FILE.read_bytes()
        with patch.object(videos.os, "replace", side_effect=OSError("disk failure")):
            self.assertEqual(self.edit(tags=["New topic"]).status_code, 500)
        self.assertEqual(videos.METADATA_FILE.read_bytes(), before)
        self.assertEqual(videos.get_video(self.id_a)["tags"][0]["name"], "Cooling System")
        with ThreadPoolExecutor(max_workers=5) as pool:
            tags = list(pool.map(videos.create_tag, ["Pump", "pump", " PUMP ", "Pump", "pump"]))
        self.assertEqual(len({tag["id"] for tag in tags}), 1)

    def test_corrupt_metadata_keeps_legacy_reads_and_never_overwrites_original(self):
        broken = b'{"schema_version":1,"videos":'
        videos.METADATA_FILE.write_bytes(broken)
        with self.assertLogs(videos.log, level="ERROR"):
            videos.refresh_index()
        self.assertEqual(len(videos.list_videos()), 4)
        self.assertEqual(self.recommend("UPS startup")[0]["id"], videos.id_for_path(self.legacy))
        self.assertEqual(self.edit().status_code, 422)
        self.assertEqual(videos.METADATA_FILE.read_bytes(), broken)

    def test_thumbnail_uses_a_real_still_is_cached_and_has_clean_codec_fallback(self):
        import cv2
        import numpy as np
        path = videos.VIDEOS_ROOT / "Preview.avi"
        writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"MJPG"), 5, (64, 48))
        self.assertTrue(writer.isOpened(), "Existing OpenCV must encode the preview fixture")
        try:
            for i in range(6):
                writer.write(np.full((48, 64, 3), (50, 110, 180), dtype=np.uint8))
        finally:
            writer.release()
        videos.refresh_index()
        video_id = videos.id_for_path(path)
        url = "/reference/gallery/videos/" + video_id + "/thumbnail"
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["content-type"], "image/jpeg")
        image = cv2.imdecode(np.frombuffer(response.content, dtype=np.uint8), cv2.IMREAD_COLOR)
        self.assertEqual(image.shape, (360, 480, 3))
        with patch.object(cv2, "VideoCapture", side_effect=AssertionError("Cached thumbnail must not decode twice")):
            self.assertEqual(self.client.get(url).content, response.content)
        with patch.object(videos, "thumbnail", side_effect=ValueError("Unsupported codec")):
            fallback = self.client.get("/reference/gallery/videos/" + self.id_a + "/thumbnail")
            self.assertEqual(fallback.status_code, 200)
            self.assertEqual(fallback.headers["content-type"], "image/svg+xml")

    def test_quest_recording_from_any_technician_lands_in_the_video_library(self):
        # Regression: recordings used to be filed under Documents while the dialog promised
        # the reference video library, so they never appeared in Pictures & Videos > Videos.
        response = self.client.post("/screen-recordings/upload", headers=self.headers["reader"],
                                    data={"display_name": "AAG cable check", "tags": "Quest, live display",
                                          "source": "Quest live screen recording"},
                                    files={"video_file": ("AAG cable check.webm", b"media")})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertTrue(response.json()["success"], response.text)
        video = videos.list_videos("AAG cable check")[0]
        self.assertEqual([tag["name"] for tag in video["tags"]], ["Quest", "live display"])
        self.assertIn("saved by reader", video["description"])
        self.assertTrue(video["url"].startswith("/static/procedure-videos/AAG%20cable%20check"))
        # Same name twice never overwrites the first clip.
        self.client.post("/screen-recordings/upload", headers=self.headers["reader"], data={"display_name": "AAG cable check"},
                         files={"video_file": ("x.webm", b"media2")})
        self.assertEqual(len(videos.list_videos("AAG cable check")), 2)

    def test_quest_recording_upload_rejects_other_files_and_anonymous_users(self):
        before = set(videos.VIDEOS_ROOT.rglob("*"))
        response = self.client.post("/screen-recordings/upload", headers=self.headers["reader"], data={"display_name": "Bad"},
                                    files={"video_file": ("clip.mp4", b"media")})
        self.assertFalse(response.json()["success"])
        self.assertEqual(self.client.post("/screen-recordings/upload", data={"display_name": "Anon"},
                                          files={"video_file": ("clip.webm", b"media")}).status_code, 401)
        self.assertEqual(set(videos.VIDEOS_ROOT.rglob("*")), before)

    def test_failed_upload_metadata_rolls_back_new_file_without_affecting_old_videos(self):
        before = set(videos.VIDEOS_ROOT.rglob("*"))
        with patch.object(videos.os, "replace", side_effect=OSError("disk full")):
            response = self.client.post("/reference/gallery/videos/upload", headers=self.headers["admin"], data={"display_name": "Rollback clip"}, files={"video_file": ("clip.mp4", b"media")})
            self.assertEqual(response.status_code, 500)
        self.assertEqual(set(videos.VIDEOS_ROOT.rglob("*")), before)
        self.assertEqual(len(videos.list_videos()), 4)

    # ---- Folders, replacing a file and removing a tag from every video.

    def test_folders_are_metadata_so_moving_keeps_the_file_id_and_links(self):
        files = set(videos.VIDEOS_ROOT.rglob("*"))
        url = videos.get_video(self.id_a)["url"]
        response = self.edit(folder="Installation and removal")
        self.assertEqual(response.status_code, 200, response.text)
        video = response.json()["video"]
        self.assertEqual((video["id"], video["url"], video["folder"]), (self.id_a, url, "Installation and removal"))
        self.assertEqual(set(videos.VIDEOS_ROOT.rglob("*")), files, "No file is moved")
        # Same name in another letter case is the same folder; None keeps the folder; "" takes it out.
        self.edit(self.id_b, name="Cooling Water Troubleshooting", folder="INSTALLATION AND REMOVAL")
        folders = self.client.get("/reference/gallery/video-folders").json()["folders"]
        self.assertEqual([(f["name"], f["video_count"]) for f in folders], [("Installation and removal", 2)])
        self.assertEqual(self.edit(tags=["Pump"]).json()["video"]["folder"], "Installation and removal")
        self.assertEqual(self.edit(folder="").json()["video"]["folder"], "")
        videos.refresh_index()  # survives a restart
        self.assertEqual(videos.get_video(self.id_b)["folder_id"], folders[0]["id"])
        self.assertEqual(self.edit(folder="x" * 81).status_code, 422)

    def test_empty_folders_can_be_created_by_admins_and_are_listed(self):
        for user in ["reader", "delegate"]:
            self.assertEqual(self.client.post("/reference/gallery/video-folders", headers=self.headers[user], json={"name": "Blocked"}).status_code, 403)
        self.assertEqual(self.client.post("/reference/gallery/video-folders", json={"name": "Anon"}).status_code, 401)
        created = self.client.post("/reference/gallery/video-folders", headers=self.headers["admin"], json={"name": "  Operation   and switching "})
        self.assertEqual(created.status_code, 201, created.text)
        again = self.client.post("/reference/gallery/video-folders", headers=self.headers["super"], json={"name": "operation and switching"})
        self.assertEqual(again.json()["folder"]["id"], created.json()["folder"]["id"])
        self.assertEqual(self.client.get("/reference/gallery/video-folders").json()["folders"],
                         [{"id": created.json()["folder"]["id"], "name": "Operation and switching", "video_count": 0}])

    def test_upload_into_a_new_folder_and_quest_recordings_folder(self):
        response = self.client.post("/reference/gallery/videos/upload", headers=self.headers["admin"],
                                   data={"display_name": "UPS start-up", "folder": "Operation and switching"},
                                   files={"video_file": ("ups.mp4", b"media")})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(videos.list_videos("UPS start-up")[0]["folder"], "Operation and switching")
        self.client.post("/screen-recordings/upload", headers=self.headers["reader"], data={"display_name": "Cast clip"},
                         files={"video_file": ("cast.webm", b"media")})
        self.assertEqual(videos.list_videos("Cast clip")[0]["folder"], "Quest recordings")
        bad = self.client.post("/reference/gallery/videos/upload", headers=self.headers["admin"],
                              data={"display_name": "Bad folder", "folder": "x" * 81}, files={"video_file": ("b.mp4", b"media")})
        self.assertEqual(bad.status_code, 422)
        self.assertEqual(videos.list_videos("Bad folder"), [])

    def test_replacing_the_file_keeps_metadata_and_the_id_for_the_same_type(self):
        self.edit(folder="Installation and removal")
        route = "/reference/gallery/videos/" + self.id_a + "/file"
        for user in ["reader", "delegate"]:
            self.assertEqual(self.client.post(route, headers=self.headers[user], files={"video_file": ("new.mp4", b"x")}).status_code, 403)
        self.assertEqual(self.client.post(route, headers=self.headers["admin"], files={"video_file": ("new.exe", b"x")}).status_code, 400)
        self.assertEqual(self.client.post(route, headers=self.headers["admin"], files={"video_file": ("new.mp4", b"")}).status_code, 422)
        self.assertEqual(self.a.read_bytes(), b"unchanged-video-content", "A failed replace keeps the old file")
        response = self.client.post(route, headers=self.headers["admin"], files={"video_file": ("new.mp4", b"new-video")})
        self.assertEqual(response.status_code, 200, response.text)
        video = response.json()["video"]
        self.assertEqual((video["id"], video["folder"], len(video["tags"])), (self.id_a, "Installation and removal", 3))
        self.assertEqual(self.a.read_bytes(), b"new-video")
        self.assertEqual(list(videos.VIDEOS_ROOT.glob(".*.uploading")), [])
        self.assertEqual(self.client.post("/reference/gallery/videos/unknown/file", headers=self.headers["admin"],
                                          files={"video_file": ("new.mp4", b"x")}).status_code, 404)

    def test_replacing_with_another_type_moves_metadata_to_the_new_file(self):
        self.edit(folder="Installation and removal")
        response = self.client.post("/reference/gallery/videos/" + self.id_a + "/file", headers=self.headers["admin"],
                                    files={"video_file": ("new.webm", b"webm-video")})
        self.assertEqual(response.status_code, 200, response.text)
        video = response.json()["video"]
        self.assertNotEqual(video["id"], self.id_a)
        self.assertEqual((video["name"], video["folder"], video["type"]), ("Main Engine Cooling System Inspection", "Installation and removal", "webm"))
        self.assertFalse(self.a.exists())
        self.assertEqual(len(videos.list_videos()), 4)
        self.assertEqual(self.client.get("/reference/gallery/videos/" + self.id_a).status_code, 404)
        videos.refresh_index()
        self.assertEqual(len(videos.get_video(video["id"])["tags"]), 3)

    def test_force_remove_takes_a_used_tag_off_every_video(self):
        self.edit(tags=["Cooling System", "Inspection"])
        self.edit(self.id_b, name="Cooling Water Troubleshooting", tags=["Cooling System"])
        tag = videos.get_video(self.id_a)["tags"][0]
        route = "/reference/gallery/video-tags/" + tag["id"]
        self.assertEqual(self.client.delete(route, headers=self.headers["reader"], params={"force": "true"}).status_code, 403)
        self.assertEqual(self.client.delete(route, headers=self.headers["admin"]).status_code, 422)
        self.assertEqual(self.client.delete(route, headers=self.headers["admin"], params={"force": "true"}).status_code, 200)
        self.assertEqual([t["name"] for t in videos.get_video(self.id_a)["tags"]], ["Inspection"])
        self.assertEqual(videos.get_video(self.id_b)["tags"], [])
        videos.refresh_index()
        self.assertNotIn(tag["id"], json.loads(videos.METADATA_FILE.read_text())["tags"])

    def test_old_metadata_without_folders_still_loads(self):
        self.edit()
        stored = json.loads(videos.METADATA_FILE.read_text())
        stored.pop("folders", None)
        videos.METADATA_FILE.write_text(json.dumps(stored))
        videos.refresh_index()
        self.assertEqual(videos.get_video(self.id_a)["folder"], "")
        self.assertEqual(self.edit(folder="New").json()["video"]["folder"], "New")


if __name__ == "__main__":
    unittest.main()
