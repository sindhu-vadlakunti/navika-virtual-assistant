import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import documents
import quest_capture
import reference_videos


class QuestCaptureRecordingTests(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        root = Path(self.tmp.name)
        self.recordings = root / "recordings"
        self.recordings.mkdir()
        self.uploads = root / "uploaded"
        patches = [
            patch.object(quest_capture, "RECORDINGS_DIR", self.recordings),
            patch.object(documents, "UPLOAD_DIR", self.uploads),
            patch.object(documents, "DOCUMENTS_FILE", root / "documents.json"),
            patch.object(reference_videos, "VIDEOS_ROOT", root / "procedure_videos"),
            patch.object(reference_videos, "METADATA_FILE", root / "video_library.json"),
            patch.object(reference_videos, "THUMBNAILS_ROOT", root / "thumbnails"),
            patch.object(quest_capture.quest_gateway, "get_status", return_value={"navika_cast": {"recording": {"active": False}}}),
        ]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        reference_videos.refresh_index()
        self.addCleanup(reference_videos.refresh_index)  # back to the real library after patches stop
        self.addCleanup(self.tmp.cleanup)

    def _recording(self, rid, state="ready", duration=4.2):
        (self.recordings / f"{rid}.mp4").write_bytes(b"\x00\x00\x00\x18ftypisom" + b"\x00" * 64)
        (self.recordings / f"{rid}.json").write_text(json.dumps({
            "id": rid, "state": state, "started_at": "2026-10-07T10:00:00Z", "duration_s": duration,
            "width": 1920, "height": 1080, "complete": state == "ready",
        }))

    def test_list_marks_a_crashed_recording_interrupted(self):
        self._recording("quest-cast-a")
        self._recording("quest-cast-b", state="recording")
        items = {item["id"]: item for item in quest_capture.list_recordings()}
        self.assertEqual(items["quest-cast-a"]["state"], "ready")
        self.assertEqual(items["quest-cast-b"]["state"], "interrupted")
        self.assertEqual(items["quest-cast-a"]["url"], "/quest/recordings/quest-cast-a/file")

    def test_save_moves_the_mp4_into_pictures_and_videos(self):
        # Regression: saved recordings must appear under Pictures & Videos > Videos, not Documents.
        self._recording("quest-cast-a")
        result = quest_capture.save_recording("quest-cast-a", "tech1", "AAG cable check", "inspection, cable")
        video = reference_videos.list_videos("AAG cable check")[0]
        self.assertEqual(result["video"]["id"], video["id"])
        self.assertEqual(video["type"], "mp4")
        self.assertEqual([t["name"] for t in video["tags"]], ["inspection", "cable"])
        self.assertIn("1920×1080", video["description"])
        self.assertIn("saved by tech1", video["description"])
        self.assertTrue((reference_videos.VIDEOS_ROOT / "AAG cable check.mp4").is_file())
        self.assertFalse((self.recordings / "quest-cast-a.mp4").exists())
        self.assertFalse((self.recordings / "quest-cast-a.json").exists())
        self.assertEqual(documents.list_documents(), [])

    def test_failed_library_registration_preserves_recording_and_retry(self):
        self._recording("quest-cast-retry")
        original = (self.recordings / "quest-cast-retry.mp4").read_bytes()
        with patch.object(reference_videos, "_save", side_effect=OSError("disk full")):
            with self.assertRaises(quest_capture.CaptureError):
                quest_capture.save_recording("quest-cast-retry", "tech", "Retry clip")
        self.assertEqual((self.recordings / "quest-cast-retry.mp4").read_bytes(), original)
        self.assertTrue((self.recordings / "quest-cast-retry.json").exists())
        result = quest_capture.save_recording("quest-cast-retry", "tech", "Retry clip")
        self.assertEqual(result["video"]["name"], "Retry clip")
        self.assertFalse((self.recordings / "quest-cast-retry.mp4").exists())

    def test_cannot_save_or_discard_while_recording(self):
        self._recording("quest-cast-live", state="recording")
        status = {"navika_cast": {"recording": {"active": True, "id": "quest-cast-live"}}}
        with patch.object(quest_capture.quest_gateway, "get_status", return_value=status):
            with self.assertRaises(quest_capture.CaptureError) as ctx:
                quest_capture.save_recording("quest-cast-live", "tech1", "x")
            self.assertEqual(ctx.exception.code, "still_recording")

    def test_discard_and_invalid_ids(self):
        self._recording("quest-cast-a")
        quest_capture.discard_recording("quest-cast-a")
        self.assertEqual(list(self.recordings.iterdir()), [])
        for bad in ("../secret", "a/b", "", "x" * 65):
            with self.assertRaises(quest_capture.CaptureError):
                quest_capture.recording_file(bad)
        with self.assertRaises(quest_capture.CaptureError) as ctx:
            quest_capture.save_recording("quest-cast-missing", "tech1", "x")
        self.assertEqual(ctx.exception.code, "recording_not_found")

    def test_unusable_name_is_rejected_and_recording_kept(self):
        self._recording("quest-cast-a")
        with self.assertRaises(quest_capture.CaptureError) as ctx:
            quest_capture.save_recording("quest-cast-a", "tech1", "///")
        self.assertEqual(ctx.exception.code, "invalid_recording_details")
        self.assertTrue((self.recordings / "quest-cast-a.mp4").exists())
        self.assertEqual(reference_videos.list_videos(), [])

    def test_gop_parser(self):
        blob = bytes([1]) + (5).to_bytes(8, "big") + (3).to_bytes(4, "big") + b"abc"
        blob += bytes([0]) + (6).to_bytes(8, "big") + (2).to_bytes(4, "big") + b"de"
        self.assertEqual(quest_capture.parse_gop(blob), [(True, 5, b"abc"), (False, 6, b"de")])
        with self.assertRaises(quest_capture.CaptureError):
            quest_capture.decode_last_frame(blob[17:])  # does not start with a keyframe


if __name__ == "__main__":
    unittest.main()
