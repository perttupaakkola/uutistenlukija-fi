"""15 Dec 2026: the Hermes gateway stalled ~51 s before the writer turn started; the CLI exited
non-zero with no answer and story d53ed231 lost an attempt. The next call 15 min later worked.
A fast non-login failure is retried once inside the same call, never more."""
import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from news_mvp import editorial
from news_mvp.editorial import HermesModel, ModelUnavailable

ANSWER = subprocess.CompletedProcess([], 0, stdout='{"ok": true}', stderr="session_id: abc\n")
FAST_FAIL = subprocess.CompletedProcess([], 1, stdout="", stderr="turn never started token=SECRETVALUE123\n")
LOGIN = subprocess.CompletedProcess([], 1, stdout="", stderr="HTTP 429: You've hit your session limit")


class FastFailureRetryTest(unittest.TestCase):
    def call(self, outcomes, clock=None):
        with tempfile.TemporaryDirectory() as home:
            profile = Path(home) / ".hermes/profiles/news-mvp"
            profile.mkdir(parents=True)
            (profile / "config.yaml").write_text("x: 1\n")
            diag = Path(home) / "model-failures"
            run = mock.Mock(side_effect=outcomes)
            patches = [mock.patch.object(editorial.Path, "home", return_value=Path(home)),
                       mock.patch.object(editorial.subprocess, "run", run),
                       mock.patch.object(editorial.time, "sleep")]
            if clock is not None:
                patches.append(mock.patch.object(editorial.time, "monotonic", side_effect=clock))
            for p in patches:
                p.start()
            try:
                model = HermesModel("hermes", diagnostics_dir=diag)
                try:
                    value, error = model.call("writer", {"fixture": False, "kind": "news"}), None
                except Exception as exc:  # noqa: BLE001
                    value, error = None, exc
                files = [json.loads(f.read_text()) for f in sorted(diag.glob("*.json"))] if diag.exists() else []
            finally:
                for p in reversed(patches):
                    p.stop()
            return value, error, run.call_count, files

    def test_fast_failure_then_answer_is_retried_once(self):
        value, error, calls, files = self.call([FAST_FAIL, ANSWER])
        self.assertIsNone(error)
        self.assertEqual(value, {"ok": True})
        self.assertEqual(calls, 2)
        self.assertEqual(len(files), 1)
        self.assertTrue(files[0]["retried"])
        self.assertIn("turn never started", files[0]["stderr_tail"])
        self.assertNotIn("SECRETVALUE123", files[0]["stderr_tail"])

    def test_retry_is_bounded_to_one(self):
        value, error, calls, files = self.call([FAST_FAIL, FAST_FAIL, ANSWER])
        self.assertIsInstance(error, RuntimeError)
        self.assertNotIsInstance(error, ModelUnavailable)
        self.assertEqual(calls, 2)
        self.assertEqual([f["retried"] for f in files], [True, False])

    def test_login_outage_is_not_retried(self):
        value, error, calls, files = self.call([LOGIN, ANSWER])
        self.assertIsInstance(error, ModelUnavailable)
        self.assertEqual(calls, 1)

    def test_slow_failure_is_not_retried(self):
        # A failure after a long turn may have spent a full model answer; do not repeat it.
        value, error, calls, files = self.call([FAST_FAIL, ANSWER], clock=[0.0, 250.0])
        self.assertIsInstance(error, RuntimeError)
        self.assertEqual(calls, 1)

    def test_live_adapter_keeps_private_diagnostics(self):
        from news_mvp.controller import hermes_model
        model = hermes_model({"editorial_timeout_seconds": 300, "state_dir": "/tmp/state"})
        self.assertEqual(model.diagnostics_dir, Path("/tmp/state/model-failures"))


if __name__ == "__main__":
    unittest.main()
