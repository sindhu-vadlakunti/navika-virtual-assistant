"""Tests for speech-only answer cleanup."""

import tempfile
import unittest
from pathlib import Path

from unittest.mock import patch

from hindi_transliteration import transliterate_for_speech_fast
from tts_module import (
    _backend_id,
    _cache_path_for_text,
    _prepare_hinglish_for_speech,
    _speech_plan,
    _split_for_indic_parler,
    _strip_espeak_language_markers,
    _strip_markdown_for_speech,
    _normalize_english_for_speech,
    cached_text_to_speech_base64,
    text_to_speech,
    text_to_speech_stream,
)


class SpeechCleanupTests(unittest.TestCase):
    def test_markdown_is_not_sent_to_sapi(self):
        answer = """* How is the antenna steered?

- **Elevation**: Electronic steering via phase shifters.
- **Azimuth**: Mechanical rotation.
"""
        self.assertEqual(
            _strip_markdown_for_speech(answer),
            "How is the antenna steered? Elevation: Electronic steering via "
            "phase shifters. Azimuth: Mechanical rotation.",
        )

    def test_backend_mapping_is_strict(self):
        for language in ("en", "hi", "hinglish"):
            self.assertIn("maya3:", _backend_id(language))
            self.assertIn("Nivedita", _backend_id(language))
        with self.assertRaises(ValueError):
            _backend_id("fr")

    def test_english_procedure_labels_and_numbers_sound_natural(self):
        spoken = _normalize_english_for_speech(
            "FSU Global Failure: STEP 1. Check the 3D ASR. "
            "STEP 12. Inspect CB7, J1 and 196VDC."
        )
        self.assertEqual(
            spoken,
            "F S U Global Failure: Step one. Check the three D A S R. "
            "Step twelve. Inspect CB7, J1 and 196VDC.",
        )

    def test_dense_fault_acronyms_and_reinsert_are_spoken_distinctly(self):
        spoken = _normalize_english_for_speech(
            "Check the SCG / PCR cabinet. Remove and re-insert ECBU "
            "(Equipment Control and BITE Unit), LOSU (Local Oscillator Unit) "
            "and approach OEM."
        )
        self.assertEqual(
            spoken,
            "Check the S C G or P C R cabinet. Remove and insert again "
            "E C B U (Equipment Control and bite Unit), L O S U "
            "(Local Oscillator Unit) and approach O E M.",
        )

    def test_formatted_number_and_radar_are_spoken_as_whole_words(self):
        spoken = _normalize_english_for_speech(
            "RADAR processed 1,212 reports and BITE remained healthy."
        )
        self.assertEqual(
            spoken,
            "radar processed one thousand two hundred twelve reports and bite remained healthy.",
        )

    def test_sub_components_uses_clear_spoken_wording(self):
        spoken = _normalize_english_for_speech(
            "It consists of three sub-components, though their details are unavailable."
        )
        self.assertEqual(
            spoken,
            "It consists of three smaller components, though their details are unavailable.",
        )

    def test_english_uses_maya(self):
        with patch(
            "tts_module._synthesize_maya_to_mp3_bytes", return_value=b"mp3"
        ) as maya:
            with tempfile.TemporaryDirectory() as directory:
                output = Path(directory) / "english.mp3"
                text_to_speech("English test", output_path=output, language="en")
        maya.assert_called_once_with("English test", "en")

    def test_hindi_uses_maya(self):
        with patch(
            "tts_module._synthesize_maya_to_mp3_bytes", return_value=b"mp3"
        ) as maya:
            with tempfile.TemporaryDirectory() as directory:
                output = Path(directory) / "hindi.mp3"
                text_to_speech("Hindi test", output_path=output, language="hi")
        maya.assert_called_once_with("Hindi test", "hi")

    def test_hinglish_preparation_is_continuous_roman_text(self):
        spoken = _prepare_hinglish_for_speech("STEP 1. FSU global failure ko check karen.")
        self.assertIn("Step ek", spoken)
        self.assertIn("FSU", spoken)
        self.assertIn("global failure", spoken)
        self.assertNotRegex(spoken, r"[ऀ-ॿ]")

    def test_hinglish_selects_maya_backend(self):
        self.assertIn("maya3:", _backend_id("hinglish"))

    def test_espeak_language_markers_are_not_spoken(self):
        self.assertEqual(
            _strip_espeak_language_markers("(en)kabinət ko dhyan se(hi)"),
            "kabinət ko dhyan se",
        )

    def test_fast_transliteration_never_calls_llm(self):
        with patch("hindi_transliteration.requests.post") as post:
            converted = transliterate_for_speech_fast("PCR kya hai")
        self.assertEqual(converted, "PCR क्या है")
        post.assert_not_called()

    def test_stream_chunks_are_short_and_word_safe(self):
        text = "word " * 50
        chunks = _split_for_indic_parler(text.strip(), max_chars=40)
        self.assertGreater(len(chunks), 1)
        self.assertTrue(all(len(chunk) <= 40 for chunk in chunks))
        self.assertEqual(" ".join(chunks), text.strip())

    def test_hindi_and_hinglish_share_maya_cache(self):
        backend = _backend_id("hi")
        self.assertEqual(
            str(_cache_path_for_text("same answer", backend, "hi")),
            str(_cache_path_for_text("same answer", backend, "hinglish")),
        )

    def test_cached_only_lookup_never_synthesizes(self):
        with tempfile.TemporaryDirectory() as directory, patch(
            "tts_module.CACHE_DIR", Path(directory)
        ), patch("tts_module._synthesize_maya_to_mp3_bytes") as maya:
            self.assertEqual(cached_text_to_speech_base64("fixed answer", "hi"), "")
            cache_path = _cache_path_for_text("fixed answer", _backend_id("hi"), "hi")
            cache_path.write_bytes(b"mp3")
            self.assertEqual(cached_text_to_speech_base64("fixed answer", "hinglish"), "bXAz")
        maya.assert_not_called()

    def test_stream_callback_receives_maya_chunk(self):
        published = []

        def synthesize(_text, _language, on_chunk=None):
            on_chunk(b"first-mp3", 0)
            return b"complete-mp3"

        with tempfile.TemporaryDirectory() as directory, patch(
            "tts_module.CACHE_DIR", Path(directory)
        ), patch("tts_module._synthesize_maya_to_mp3_bytes", side_effect=synthesize):
            path = text_to_speech_stream(
                "PCR kya hai", "hi", lambda audio, index: published.append((audio, index))
            )

        self.assertEqual(published, [(b"first-mp3", 0)])
        self.assertTrue(path.endswith(".mp3"))

    def test_maya3_keeps_native_hinglish_without_llm_transliteration(self):
        with patch("tts_module.maya3_tts.synthesize", return_value=b"mp3") as maya:
            from tts_module import _synthesize_maya_to_mp3_bytes
            _synthesize_maya_to_mp3_bytes("**PCR** ko check karo.", "hi")
        maya.assert_called_once_with("PCR ko check karo.", "hi", on_chunk=None)

    def test_failed_stream_does_not_leave_a_partial_cache(self):
        def fail(_text, _language, on_chunk=None):
            on_chunk(b"first-mp3", 0)
            raise RuntimeError("connection interrupted")
        with tempfile.TemporaryDirectory() as directory, patch(
            "tts_module.CACHE_DIR", Path(directory)
        ), patch("tts_module._synthesize_maya_to_mp3_bytes", side_effect=fail):
            with self.assertRaises(RuntimeError):
                text_to_speech_stream("Interrupted answer", "en", lambda *_: None)
            self.assertEqual(list(Path(directory).iterdir()), [])


if __name__ == "__main__":
    unittest.main()
