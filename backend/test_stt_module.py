"""Tests for offline speech-to-text behavior."""

import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import stt_module


class SpeechToTextTests(unittest.TestCase):
    def _audio_file(self):
        tmp = tempfile.NamedTemporaryFile(suffix=".webm", delete=False)
        tmp.write(b"test audio bytes")
        tmp.close()
        self.addCleanup(Path(tmp.name).unlink, missing_ok=True)
        return tmp.name

    def test_transcription_always_uses_local_whisper(self):
        with patch.object(
            stt_module,
            "_transcribe_locally",
            return_value="3d asr ka mukhya karya kya hai",
        ) as local:
            result = stt_module.transcribe_audio(self._audio_file())

        self.assertEqual(result, "3d asr ka mukhya karya kya hai")
        local.assert_called_once()

    def test_offline_environment_is_enforced(self):
        self.assertEqual(stt_module.os.environ["HF_HUB_OFFLINE"], "1")
        self.assertEqual(stt_module.os.environ["TRANSFORMERS_OFFLINE"], "1")

    def test_missing_audio_file_is_reported(self):
        with self.assertRaises(FileNotFoundError):
            stt_module.transcribe_audio("does-not-exist.webm")

    def test_empty_vad_result_retries_without_vad(self):
        model = unittest.mock.Mock()
        info = SimpleNamespace(language="en", language_probability=0.9)
        spoken = SimpleNamespace(text="What is the function of 3D ASR?")
        model.transcribe.side_effect = [([], info), ([spoken], info)]

        normalized_audio = object()
        with patch.object(
            stt_module, "_get_local_model", return_value=model
        ), patch.object(
            stt_module, "_normalized_audio_for_retry", return_value=normalized_audio
        ):
            result = stt_module._transcribe_locally(self._audio_file())

        self.assertEqual(result, "What is the function of 3D ASR?")
        self.assertEqual(model.transcribe.call_count, 2)
        first_options = model.transcribe.call_args_list[0].kwargs
        retry_options = model.transcribe.call_args_list[1].kwargs
        self.assertTrue(first_options["vad_filter"])
        self.assertFalse(retry_options["vad_filter"])
        self.assertEqual(retry_options["language"], "en")
        self.assertIs(model.transcribe.call_args_list[1].args[0], normalized_audio)

    def test_known_whisper_hallucination_is_recovered(self):
        model = unittest.mock.Mock()
        auto_info = SimpleNamespace(language="en", language_probability=0.68)
        forced_info = SimpleNamespace(language="en", language_probability=1.0)
        hallucination = SimpleNamespace(
            text="Thank you all for your time, and we'll see you in the next video."
        )
        recovered = SimpleNamespace(text="PCR kya hai?")
        model.transcribe.side_effect = [
            ([hallucination], auto_info),
            ([recovered], forced_info),
        ]

        with patch.object(
            stt_module, "_get_local_model", return_value=model
        ), patch.object(
            stt_module, "_normalized_audio_for_retry", return_value=object()
        ):
            result = stt_module._transcribe_locally(self._audio_file())

        self.assertEqual(result, "PCR kya hai?")

    def test_unrecoverable_hallucination_returns_no_query(self):
        model = unittest.mock.Mock()
        info = SimpleNamespace(language="en", language_probability=0.9)
        bad = SimpleNamespace(text="Thanks for watching")
        model.transcribe.side_effect = [([bad], info), ([bad], info), ([bad], info)]

        with patch.object(
            stt_module, "_get_local_model", return_value=model
        ), patch.object(
            stt_module, "_normalized_audio_for_retry", return_value=object()
        ):
            result = stt_module._transcribe_locally(self._audio_file())

        self.assertEqual(result, "")


if __name__ == "__main__":
    unittest.main()
