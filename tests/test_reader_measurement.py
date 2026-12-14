"""Exercise the actual analytics template offline, with a stub Google tag."""
from pathlib import Path
import subprocess
import unittest


class ReaderMeasurement(unittest.TestCase):
    def test_consent_and_reader_events(self):
        root = Path(__file__).resolve().parents[1]
        result = subprocess.run(
            ["node", "tests/test_analytics.cjs"], cwd=root,
            capture_output=True, text=True, timeout=15,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("PASS:", result.stdout)
