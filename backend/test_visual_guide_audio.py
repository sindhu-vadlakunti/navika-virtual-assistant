import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import visual_guide_audio


class VisualGuideAudioTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        self.root = Path(self.temp_dir.name)
        self.cache = self.root / "media" / "tts_cache"
        self.cache.mkdir(parents=True)
        self.manifest = self.root / "data" / "visual_guide_audio_manifest.json"
        self.manifest.parent.mkdir(parents=True)
        patches = [
            patch.object(visual_guide_audio, "PROJECT_ROOT", self.root),
            patch.object(visual_guide_audio, "MANIFEST_FILE", self.manifest),
            patch("storage_resolver.state", return_value={"mode": "legacy"}),
        ]
        for item in patches:
            item.start()
            self.addCleanup(item.stop)

    def _write_entry(self, instruction="Open the SCG.", language="en"):
        audio = self.cache / f"clip-{language}.mp3"
        audio.write_bytes(b"mp3-data")
        self.manifest.write_text(
            json.dumps({
                "entries": {
                    f"fault_001:1:{language}": {
                        "instruction_sha256": visual_guide_audio.instruction_sha256(instruction),
                        "audio_file": f"media/tts_cache/clip-{language}.mp3",
                        "tts_voice": visual_guide_audio.voice_fingerprint(language),
                    }
                }
            }),
            encoding="utf-8",
        )

    def test_returns_matching_pre_generated_audio(self):
        self._write_entry()
        payload = visual_guide_audio.get_step_audio_payload(
            "fault_001", 1, "Open the SCG.", "en"
        )
        self.assertTrue(payload["audio_available"])
        self.assertEqual(payload["audio_base64"], "bXAzLWRhdGE=")

    def test_rejects_stale_instruction_and_does_not_generate(self):
        self._write_entry()
        payload = visual_guide_audio.get_step_audio_payload(
            "fault_001", 1, "Different instruction", "en"
        )
        self.assertFalse(payload["audio_available"])
        self.assertEqual(payload["audio_base64"], "")

    def test_hindi_and_hinglish_share_pre_generated_hindi_audio(self):
        self._write_entry("SCG ko kholen.", "hi")
        payload = visual_guide_audio.get_step_audio_payload(
            "fault_001", 1, "SCG ko kholen.", "hinglish"
        )
        self.assertTrue(payload["audio_available"])
        self.assertEqual(payload["audio_id"], "fault_001:1:hi")

    def test_old_voice_clip_is_not_served_after_maya_switch(self):
        self._write_entry()
        contents = json.loads(self.manifest.read_text(encoding="utf-8"))
        contents["entries"]["fault_001:1:en"].pop("tts_voice")
        self.manifest.write_text(json.dumps(contents), encoding="utf-8")
        payload = visual_guide_audio.get_step_audio_payload("fault_001", 1, "Open the SCG.")
        self.assertFalse(payload["audio_available"])


if __name__ == "__main__":
    unittest.main()
