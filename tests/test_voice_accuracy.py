"""Regression tests for offline speech accuracy settings and cancel safety."""
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

from voice import configured_model, recognition_language, recognize_samples, whisper_model, transcribe


class VoiceAccuracyTests(TestCase):
    def test_explicit_model_has_precedence(self):
        with patch.dict(os.environ, {"LOCAL_ASSISTANT_WHISPER_MODEL": "C:/test/model"}, clear=True):
            self.assertEqual(configured_model(), "C:/test/model")

    def test_discover_only_complete_dedicated_model(self):
        with TemporaryDirectory() as root, patch.dict(os.environ, {"LOCALAPPDATA": root}, clear=True):
            model_dir = Path(root) / "Stark" / "models" / "whisper-small"
            model_dir.mkdir(parents=True)
            (model_dir / "config.json").touch()
            self.assertEqual(configured_model(), "")
            (model_dir / "model.bin").touch()
            (model_dir / "tokenizer.json").touch()
            self.assertEqual(configured_model(), str(model_dir))

    def test_language_default_and_override(self):
        with patch.dict(os.environ, {}, clear=True):
            self.assertEqual(recognition_language(), "en")
        for value, expected in (("te", "te"), ("auto", None), ("EN", "en")):
            with self.subTest(value=value), patch.dict(os.environ, {"LOCAL_ASSISTANT_WHISPER_LANGUAGE": value}, clear=True):
                self.assertEqual(recognition_language(), expected)

    def test_invalid_language(self):
        with patch.dict(os.environ, {"LOCAL_ASSISTANT_WHISPER_LANGUAGE": "unknown language"}, clear=True):
            with self.assertRaises(RuntimeError):
                recognition_language()

    def test_accuracy_settings_and_full_transcript(self):
        model = Mock()
        model.transcribe.return_value = (
            [SimpleNamespace(text="Open ", avg_logprob=-.3, no_speech_prob=.02),
             SimpleNamespace(text="Calculator", avg_logprob=-.2, no_speech_prob=.01)], None
        )
        token = Event()
        self.assertEqual(recognize_samples(model, "data", token, "en"), "Open Calculator")
        model.transcribe.assert_called_once_with(
            "data", language="en", task="transcribe", beam_size=4, temperature=0.0,
            condition_on_previous_text=False, vad_filter=True,
            vad_parameters={"min_silence_duration_ms": 350}
        )

    def test_low_confidence_never_becomes_task(self):
        model = Mock()
        for score, silence in ((-1.05, .1), (-.2, .8)):
            model.transcribe.return_value = ([SimpleNamespace(text="open something", avg_logprob=score, no_speech_prob=silence)], None)
            with self.assertRaisesRegex(RuntimeError, "No task was run"):
                recognize_samples(model, [], Event(), "en")

    def test_empty_speech(self):
        model = Mock()
        model.transcribe.return_value = ([], None)
        self.assertEqual(recognize_samples(model, [], Event(), "en"), "")

    def test_mid_decode_cancel_discards_partial(self):
        token = Event()
        def segments():
            yield SimpleNamespace(text="Open", avg_logprob=-.2, no_speech_prob=.1)
            token.set()
            yield SimpleNamespace(text="Calculator", avg_logprob=-.2, no_speech_prob=.1)
        model = Mock()
        model.transcribe.return_value = (segments(), None)
        self.assertEqual(recognize_samples(model, [], token, "en"), "")

    def test_cancel_before_recording(self):
        token = Event()
        token.set()
        with patch("voice.configured_model") as config:
            self.assertEqual(transcribe(Event(), token, 2), "")
            config.assert_not_called()

    def test_incomplete_model_fail_closed(self):
        with TemporaryDirectory() as root:
            whisper_model.cache_clear()
            with self.assertRaisesRegex(RuntimeError, "incomplete"):
                whisper_model(root)
