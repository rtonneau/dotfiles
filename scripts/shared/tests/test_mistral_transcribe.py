import contextlib
import importlib.util
import io
import json
import os
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch


SCRIPT = Path(__file__).resolve().parents[1] / "mistral-transcribe.py"


class TranscribeTests(unittest.TestCase):
    def setUp(self):
        spec = importlib.util.spec_from_file_location("transcribe", SCRIPT)
        self.module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.module)
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.audio = Path(self.temp.name) / "test conversation.wav"
        self.audio.write_bytes(b"audio")
        self.complete = Mock()
        self.client = Mock(return_value=SimpleNamespace(audio=SimpleNamespace(
            transcriptions=SimpleNamespace(complete=self.complete))))
        self.complete.return_value = SimpleNamespace(
            segments=[SimpleNamespace(start=0.0, end=3.2, speaker_id="speaker_1", text=" Hello é ")],
            model_dump_json=lambda **kwargs: json.dumps({"text": "Hello é", "extra": 42}))
        self.addCleanup(patch.stopall)
        patch.dict(sys.modules, {"mistralai.client": SimpleNamespace(Mistral=self.client)}).start()
        patch.dict(os.environ, {"MISTRAL_API_KEY": "test-secret"}).start()

    def run_command(self, *args):
        self.stdout, self.stderr = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(self.stdout), contextlib.redirect_stderr(self.stderr):
            return self.module.main([str(self.audio), *args])

    def test_transcription(self):
        def check_request(**kwargs):
            self.assertEqual(kwargs["model"], "voxtral-mini-transcribe-3")
            self.assertTrue(kwargs["diarize"])
            self.assertEqual(kwargs["timestamp_granularities"], ["segment"])
            self.assertEqual(kwargs["file"]["file_name"], self.audio.name)
            self.assertEqual(kwargs["file"]["content"].read(), b"audio")
            return result
        result = self.complete.return_value
        self.complete.side_effect = check_request
        self.assertEqual(self.run_command(), 0)
        self.assertEqual(json.loads(self.audio.with_suffix(".json").read_text(encoding="utf-8"))["extra"], 42)
        self.assertIn("[0.0s–3.2s] speaker_1: Hello é", self.audio.with_suffix(".txt").read_text(encoding="utf-8"))
        self.assertEqual(self.audio.read_bytes(), b"audio")

    def test_ascii_console_does_not_report_failure_after_success(self):
        buffer = io.BytesIO()
        console = io.TextIOWrapper(buffer, encoding="ascii")
        with contextlib.redirect_stdout(console):
            self.assertEqual(self.module.main([str(self.audio)]), 0)
        console.flush()
        self.assertIn(b"speaker_1", buffer.getvalue())

    def test_dry_run_without_sdk_or_key(self):
        with patch.dict(sys.modules, {"mistralai.client": None}), patch.dict(os.environ, {}, clear=True):
            self.assertEqual(self.run_command("--dry-run"), 0)
        self.client.assert_not_called()
        self.assertEqual(list(self.audio.parent.iterdir()), [self.audio])

    def test_repeated_backups_preserve_outputs(self):
        for suffix in (".txt", ".json"):
            self.audio.with_suffix(suffix).write_text("original")
        self.assertEqual(self.run_command(), 0)
        self.assertEqual(self.run_command(), 0)
        for suffix in (".txt", ".json"):
            backups = list(self.audio.parent.glob(self.audio.with_suffix(suffix).name + ".bak.*"))
            self.assertEqual(len(backups), 2)
            self.assertTrue(any(p.read_text() == "original" for p in backups))

    def test_failed_api_leaves_existing_outputs(self):
        output = self.audio.with_suffix(".txt")
        output.write_text("original")
        self.complete.side_effect = RuntimeError("test-secret")
        self.assertEqual(self.run_command(), 1)
        self.assertEqual(output.read_text(), "original")
        self.assertNotIn("test-secret", self.stderr.getvalue())
        self.assertEqual(list(self.audio.parent.glob("*.bak.*")), [])

    def test_missing_key(self):
        with patch.dict(os.environ, {"MISTRAL_API_KEY": ""}), patch.dict(sys.modules, {"keyring": None}):
            self.assertEqual(self.run_command(), 1)
        self.complete.assert_not_called()

    def test_http_error_reports_status_without_response_secrets(self):
        error = RuntimeError("test-secret private transcript")
        error.status_code = 413
        self.complete.side_effect = error
        self.assertEqual(self.run_command(), 1)
        self.assertIn("HTTP 413", self.stderr.getvalue())
        self.assertIn("too large", self.stderr.getvalue())
        self.assertNotIn("test-secret", self.stderr.getvalue())
        self.assertNotIn("private transcript", self.stderr.getvalue())

    def test_timeout_is_distinguished_from_http_failure(self):
        self.complete.side_effect = TimeoutError("test-secret")
        self.assertEqual(self.run_command(), 1)
        self.assertIn("timed out", self.stderr.getvalue())
        self.assertIn("TimeoutError", self.stderr.getvalue())
        self.assertNotIn("test-secret", self.stderr.getvalue())

    def test_unexpected_failure_reports_exception_type(self):
        self.complete.side_effect = RuntimeError("test-secret")
        self.assertEqual(self.run_command(), 1)
        self.assertIn("RuntimeError", self.stderr.getvalue())
        self.assertNotIn("test-secret", self.stderr.getvalue())

    def test_sdk_transport_timeouts(self):
        class TransportTimeout(Exception):
            pass

        for transport in ("httpx", "httpx2"):
            with self.subTest(transport=transport):
                module = SimpleNamespace(TimeoutException=TransportTimeout, RequestError=OSError)
                with patch.dict(sys.modules, {transport: module}):
                    self.complete.side_effect = TransportTimeout("test-secret")
                    self.assertEqual(self.run_command(), 1)
                    self.assertIn("timed out", self.stderr.getvalue())
                    self.assertNotIn("test-secret", self.stderr.getvalue())

    def test_missing_dependency(self):
        with patch.dict(sys.modules, {"mistralai.client": None}):
            self.assertEqual(self.run_command(), 1)
        self.assertIn("pip install", self.stderr.getvalue())

    def test_missing_input(self):
        self.audio = self.audio.parent / "absent.wav"
        self.assertEqual(self.run_command(), 1)
        self.client.assert_not_called()

    def test_unreadable_input(self):
        with patch.object(Path, "open", side_effect=PermissionError()):
            self.assertEqual(self.run_command(), 1)
        self.complete.assert_not_called()

    def test_output_cannot_replace_input(self):
        self.audio = self.audio.with_suffix(".txt")
        self.audio.write_text("audio")
        self.assertEqual(self.run_command(), 1)
        self.client.assert_not_called()

    def test_bad_segments_leave_outputs_untouched(self):
        for segments in (None, [], [SimpleNamespace(start=None, end=1, text="bad", speaker_id=None)]):
            with self.subTest(segments=segments):
                self.complete.return_value.segments = segments
                self.assertEqual(self.run_command(), 1)
                self.assertFalse(self.audio.with_suffix(".txt").exists())


if __name__ == "__main__":
    unittest.main()
