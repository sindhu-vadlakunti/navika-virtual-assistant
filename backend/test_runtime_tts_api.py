import unittest
from unittest.mock import patch

import rag_server


class RuntimeTtsApiTests(unittest.TestCase):
    def test_uses_normal_server_voice_and_returns_unity_mp3_contract(self):
        with patch.object(rag_server, "text_to_speech_base64", return_value="bXAz") as synthesize:
            response = rag_server.synthesize_runtime_tts(
                rag_server.RuntimeTTSRequest(text="Check the receiver unit.", language="en")
            )

        self.assertTrue(response.success)
        self.assertTrue(response.audio_available)
        self.assertEqual(response.audio_base64, "bXAz")
        self.assertEqual(response.audio_format, "mp3")
        self.assertEqual(response.audio_mime_type, "audio/mpeg")
        self.assertEqual(response.language, "en")
        self.assertTrue(response.audio_id.startswith("runtime-tts-"))
        synthesize.assert_called_once_with("Check the receiver unit.", language="en")

    def test_hinglish_uses_the_same_hindi_server_voice_route(self):
        with patch.object(rag_server, "text_to_speech_base64", return_value="bXAz") as synthesize:
            response = rag_server.synthesize_runtime_tts(
                rag_server.RuntimeTTSRequest(text="Receiver unit check karo.", language="hinglish")
            )

        self.assertTrue(response.success)
        self.assertEqual(response.language, "hi")
        synthesize.assert_called_once_with("Receiver unit check karo.", language="hi")

    def test_empty_tts_result_keeps_text_client_safe(self):
        with patch.object(rag_server, "text_to_speech_base64", return_value=""):
            response = rag_server.synthesize_runtime_tts(
                rag_server.RuntimeTTSRequest(text="Check the receiver unit.", language="en")
            )

        self.assertFalse(response.success)
        self.assertFalse(response.audio_available)
        self.assertFalse(response.audio_base64)
        self.assertIn("did not return", response.error)


if __name__ == "__main__":
    unittest.main()
