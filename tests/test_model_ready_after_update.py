"""1 Jan 2027: the first command after a Hermes update checked a 1.5 GB history file for 168 s before the
model was asked. The story reader's 150 s ran out, and the killed check would have started over each time.
Here a small stand-in for Hermes behaves the same way: slow until one command has finished its check."""
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from news_mvp import editorial
from news_mvp.editorial import HermesModel, ModelUnavailable

FAKE = """#!/bin/sh
here="$(dirname "$0")"
echo "$*" >> "$here/calls"
if [ "$(cat "$here/checked" 2>/dev/null)" != "$(git -C "$here" rev-parse HEAD)" ]; then
  sleep 2; git -C "$here" rev-parse HEAD > "$here/checked"
fi
case "$*" in *chat*) cat > /dev/null; echo '{"ok": true}';; esac
"""


class AfterUpdateTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name)
        (self.home / ".hermes/profiles/news-mvp").mkdir(parents=True)
        (self.home / ".hermes/profiles/news-mvp/config.yaml").write_text("x: 1\n")
        self.repo = self.home / "hermes-agent"
        self.bin = self.repo / "venv/bin"
        self.bin.mkdir(parents=True)
        (self.bin / "hermes").write_text(FAKE)
        os.chmod(self.bin / "hermes", 0o755)
        subprocess.run(["git", "init", "-q", str(self.repo)], check=True)
        self.update()
        for patch in (mock.patch.object(editorial.Path, "home", return_value=self.home),
                      mock.patch.object(editorial, "current_default_model_args", return_value=[]),
                      mock.patch.object(HermesModel, "_prepared", None)):
            patch.start()
            self.addCleanup(patch.stop)

    def update(self):
        subprocess.run(["git", "-C", str(self.repo), "-c", "user.name=t", "-c", "user.email=t@example.invalid",
                        "commit", "-q", "--allow-empty", "-m", "update"], check=True)

    def model(self, timeout=1):
        return HermesModel(str(self.bin / "hermes"), timeout=timeout, diagnostics_dir=self.home / "failures")

    def calls(self):
        return ["chat" if " chat " in line else "check" for line in (self.bin / "calls").read_text().splitlines()]

    def test_the_check_runs_outside_the_answers_time_limit_once_per_version(self):
        ask = lambda: self.model().call("story_reader", {"releases": []})
        self.assertEqual(ask(), {"ok": True})
        self.assertEqual(ask(), {"ok": True})
        self.assertEqual(self.calls(), ["check", "chat", "chat"])
        self.update()  # an update in the middle of a publishing round
        self.assertEqual(ask(), {"ok": True})
        self.assertEqual(self.calls(), ["check", "chat", "chat", "check", "chat"])

    def test_an_endless_check_costs_no_story_an_attempt(self):
        with mock.patch.object(HermesModel, "PREPARE_SECONDS", 0.5), self.assertRaises(ModelUnavailable):
            self.model().call("writer", {"fixture": False, "kind": "news"})
        self.assertIsNone(HermesModel._prepared)

    def test_a_call_that_only_waited_for_an_update_costs_no_story_an_attempt(self):
        # The words of the real call of 1 Jan 2027, 07:01 UTC, which ended without a word from the model.
        (self.bin / "hermes").write_text(
            "#!/bin/sh\necho 'hermes: source-update completion failed: an update is still running; wait for it to "
            "exit, then relaunch Hermes; running with the previous dependencies' >&2\n"
            "echo 'Hermes is restarting to finish an update or restart; waiting for it to come back' >&2\nexec sleep 5\n")
        with mock.patch.object(HermesModel, "_prepare"), self.assertRaises(ModelUnavailable):
            self.model().call("writer", {"fixture": False, "kind": "news"})
        self.assertEqual(len(list((self.home / "failures").glob("*.json"))), 1)

    def test_a_call_that_runs_out_of_time_leaves_a_record(self):
        with mock.patch.object(HermesModel, "_prepare"), self.assertRaises(subprocess.TimeoutExpired):
            self.model().call("story_reader", {"releases": []})
        [record] = [json.loads(f.read_text()) for f in (self.home / "failures").glob("*.json")]
        self.assertEqual((record["role"], record["exit_code"], record["elapsed_seconds"]), ("story_reader", None, 1))


if __name__ == "__main__":
    unittest.main()
