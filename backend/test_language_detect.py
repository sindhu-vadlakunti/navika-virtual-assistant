"""Regression tests for Hindi/Hinglish routing translation."""

import unittest
from unittest.mock import Mock, patch

import language_detect


class LanguageTranslationTests(unittest.TestCase):
    def test_hindi_transcript_is_romanized_when_llm_is_unavailable(self):
        with patch.object(
            language_detect.requests, "post", side_effect=RuntimeError("offline")
        ):
            transcript = language_detect.transliterate_to_hinglish(
                "हाँ आज का दिन क्या है?"
            )

        self.assertFalse(language_detect.DEVANAGARI_RE.search(transcript))
        self.assertEqual(transcript, "haan aaj kaa din kyaa hai?")

    def test_mixed_transcript_preserves_latin_technical_terms(self):
        with patch.object(
            language_detect.requests, "post", side_effect=RuntimeError("offline")
        ):
            transcript = language_detect.transliterate_to_hinglish(
                "3D ASR रडार लो एलिवेशन अलर्ट मोड क्या है?"
            )

        self.assertFalse(language_detect.DEVANAGARI_RE.search(transcript))
        self.assertTrue(transcript.startswith("3D ASR "))
        self.assertIn("kyaa hai?", transcript)

    def test_devanagari_llm_result_is_rejected_for_transcript(self):
        response = Mock()
        response.raise_for_status.return_value = None
        response.json.return_value = {"response": "रेडार के बारे में बताओ"}

        with patch.object(language_detect.requests, "post", return_value=response):
            transcript = language_detect.transliterate_to_hinglish(
                "रेडार के बारे में बताओ"
            )

        self.assertFalse(language_detect.DEVANAGARI_RE.search(transcript))
        self.assertEqual(transcript, "redaar ke baare men bataao")

    def test_latin_transcript_does_not_call_llm(self):
        with patch.object(language_detect.requests, "post") as post:
            transcript = language_detect.transliterate_to_hinglish(
                "3D ASR radar ke baare mein batao"
            )

        self.assertEqual(transcript, "3D ASR radar ke baare mein batao")
        post.assert_not_called()

    def test_common_asr_function_wording_is_corrected_without_llm(self):
        with patch.object(language_detect.requests, "post") as post:
            translated = language_detect.translate_to_english(
                "3d asr ka mukhy karan kya hai"
            )

        self.assertEqual(translated, "What is the primary function of 3D ASR?")
        post.assert_not_called()

    def test_correct_karya_wording_uses_same_stable_translation(self):
        translated = language_detect.translate_to_english(
            "3D ASR ka mukhya karya kya hai?"
        )
        self.assertEqual(translated, "What is the primary function of 3D ASR?")

    def test_domain_term_is_protected_and_restored(self):
        response = Mock()
        response.raise_for_status.return_value = None
        response.json.return_value = {
            "response": "How should TECHTERM0 failure be fixed?"
        }

        with patch.object(language_detect.requests, "post", return_value=response) as post:
            translated = language_detect.translate_to_english(
                "GCBU failure ko kaise fix karein?"
            )

        self.assertEqual(translated, "How should GCBU failure be fixed?")
        prompt = post.call_args.kwargs["json"]["prompt"]
        self.assertIn("TECHTERM0", prompt)
        self.assertNotIn("GCBU failure ko", prompt)

    def test_translation_that_drops_domain_term_is_rejected(self):
        response = Mock()
        response.raise_for_status.return_value = None
        response.json.return_value = {
            "response": "What is the main cause of third stage surge?"
        }
        original = "3D ASR ka karan kya hai?"

        with patch.object(language_detect.requests, "post", return_value=response):
            translated = language_detect.translate_to_english(original)

        self.assertEqual(translated, original)


if __name__ == "__main__":
    unittest.main()
