import unittest
from unittest.mock import MagicMock, patch

import requests

import maya3_tts


class Maya3TtsTests(unittest.TestCase):
    def setUp(self):
        self.pcm = b"\x00\x00" * 24000
        configuration = patch(
            "maya3_tts.service.configuration",
            return_value={
                "url": "http://127.0.0.1:8080",
                "voice": "Nivedita",
                "checkpoint": "maya-research/maya2-native",
            },
        )
        configuration.start()
        self.addCleanup(configuration.stop)
        ready = patch("maya3_tts.service.ensure_ready")
        ready.start()
        self.addCleanup(ready.stop)

    def make_response(self, status_code):
        response = MagicMock()
        response.__enter__.return_value = response
        response.status_code = status_code
        response.headers = {
            "Content-Type": "audio/pcm",
            "X-Sample-Rate": "24000",
            "X-Channels": "1",
            "X-Encoding": "pcm_s16le",
            "Retry-After": "1",
        }
        response.iter_content.return_value = iter([self.pcm])
        if status_code >= 400:
            response.raise_for_status.side_effect = requests.HTTPError(
                f"{status_code} unavailable"
            )
        return response

    def test_retries_503_then_returns_audio(self):
        busy = self.make_response(503)
        success = self.make_response(200)
        with patch(
            "maya3_tts.service.requests.post",
            side_effect=[busy, success],
        ) as post, patch("maya3_tts.service.time.sleep") as sleep:
            audio = maya3_tts.synthesize("Check the receiver.", "en")

        self.assertTrue(audio)
        self.assertEqual(post.call_count, 2)
        sleep.assert_called_once_with(1.0)
        self.assertTrue(busy.__exit__.called)
        self.assertTrue(success.__exit__.called)

    def test_stops_after_bounded_503_retries(self):
        responses = [self.make_response(503) for _ in range(3)]
        with patch(
            "maya3_tts.service.requests.post",
            side_effect=responses,
        ) as post, patch("maya3_tts.service.time.sleep") as sleep:
            with self.assertRaisesRegex(requests.HTTPError, "503 unavailable"):
                maya3_tts.synthesize("Check the receiver.", "en")

        self.assertEqual(post.call_count, 3)
        self.assertEqual(sleep.call_count, 2)

    def test_retry_after_is_bounded_and_invalid_values_use_default(self):
        response = self.make_response(503)
        response.headers["Retry-After"] = "120"
        self.assertEqual(maya3_tts.service._retry_after_seconds(response), 2.0)
        response.headers["Retry-After"] = "invalid"
        self.assertEqual(maya3_tts.service._retry_after_seconds(response), 1.0)


if __name__ == "__main__":
    unittest.main()
