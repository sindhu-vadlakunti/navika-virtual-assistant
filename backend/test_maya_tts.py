import io
import unittest
from unittest.mock import MagicMock, patch

import av
import numpy as np
import requests

import maya_tts


class MayaTtsTests(unittest.TestCase):
    def setUp(self):
        self.pcm = (np.sin(np.arange(60000) * 0.1) * 8000).astype("<i2").tobytes()
        self.response = MagicMock()
        self.response.__enter__.return_value = self.response
        self.response.headers = {"Content-Type": "audio/pcm", "X-Sample-Rate": "24000",
                                 "X-Channels": "1", "X-Encoding": "pcm_s16le"}
        # Deliberately split PCM samples across HTTP blocks.
        self.response.iter_content.return_value = iter([self.pcm[:1001], self.pcm[1001:]])
        ready = patch("maya_tts.ensure_ready")
        ready.start()
        self.addCleanup(ready.stop)
        post = patch("maya_tts.requests.post", return_value=self.response)
        self.post = post.start()
        self.addCleanup(post.stop)

    def samples(self, mp3):
        with av.open(io.BytesIO(mp3)) as audio:
            frames = list(audio.decode(audio=0))
        self.assertTrue(all(frame.sample_rate == 24000 and len(frame.layout.channels) == 1 for frame in frames))
        return sum(frame.samples for frame in frames)

    def test_native_pcm_is_encoded_as_gapless_mp3(self):
        result = maya_tts.synthesize("Check the receiver.", "en")
        self.assertEqual(self.samples(result), len(self.pcm) // 2)
        payload = self.post.call_args.kwargs["json"]
        self.assertEqual(payload["voice"], "Nivedita")
        self.assertEqual(payload["response_format"], "pcm")
        self.assertTrue(payload["normalize"])
        self.assertTrue(self.response.__exit__.called)

    def test_stream_chunks_preserve_sample_count_without_padding_gaps(self):
        chunks = []
        complete = maya_tts.synthesize("Receiver ko check karo.", "hinglish",
                                       lambda audio, index: chunks.append((audio, index)))
        self.assertEqual([index for _, index in chunks], [0, 1, 2])
        self.assertEqual(sum(self.samples(audio) for audio, _ in chunks), self.samples(complete))
        self.assertEqual(self.post.call_args.kwargs["json"]["language"], "hi")

    def test_rejects_empty_or_incomplete_audio(self):
        for pcm in (b"", b"\x00"):
            with self.subTest(pcm=pcm):
                self.response.iter_content.return_value = iter([pcm])
                with self.assertRaisesRegex(RuntimeError, "empty or incomplete"):
                    maya_tts.synthesize("Test", "en")

    def test_rejects_wrong_audio_contract(self):
        for header, value in (("Content-Type", "application/json"), ("X-Sample-Rate", "48000"),
                              ("X-Channels", "2"), ("X-Encoding", "float32")):
            with self.subTest(header=header), patch.dict(self.response.headers, {header: value}):
                with self.assertRaises(RuntimeError):
                    maya_tts.synthesize("Test", "en")

    def test_network_failure_closes_response_and_propagates(self):
        self.response.iter_content.side_effect = requests.exceptions.ChunkedEncodingError("interrupted")
        with self.assertRaises(requests.exceptions.ChunkedEncodingError):
            maya_tts.synthesize("Test", "en")
        self.assertTrue(self.response.__exit__.called)

    def test_http_errors_are_not_encoded_as_audio(self):
        self.response.raise_for_status.side_effect = requests.HTTPError("503 unavailable")
        with self.assertRaises(requests.HTTPError):
            maya_tts.synthesize("Test", "en")
        self.response.iter_content.assert_not_called()

    def test_invalid_input_never_reaches_service(self):
        for text, language in (("", "en"), ("test", "fr"), ("x" * 8001, "hi")):
            with self.subTest(language=language), self.assertRaises(ValueError):
                maya_tts.synthesize(text, language)
        self.post.assert_not_called()

    def test_voice_change_changes_audio_cache_identity(self):
        original = maya_tts.backend_id("en")
        with patch("maya_tts.configuration", return_value={"url": "http://127.0.0.1:8080",
                   "checkpoint": "maya-research/maya2-native", "voice": "Other"}):
            self.assertNotEqual(original, maya_tts.backend_id("en"))

    def test_local_windows_script_path_preserves_spaces(self):
        self.assertEqual(maya_tts._wsl_path(r"C:\Users\tharu\My Project\start.sh"),
                         "/mnt/c/Users/tharu/My Project/start.sh")

    def test_health_detects_failed_model(self):
        with patch("maya_tts.requests.get") as get:
            get.return_value.json.return_value = {"ready": False, "server": {}, "failed": "CUDA OOM"}
            with self.assertRaisesRegex(RuntimeError, "CUDA OOM"):
                maya_tts._health("http://localhost:8080")


if __name__ == "__main__":
    unittest.main()
