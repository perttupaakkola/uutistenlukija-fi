"""29 Dec 2026: a good release was undone because one publisher round looked 8 seconds after the deploy."""
import json
import tempfile
import unittest
from pathlib import Path

from ops import health, ship

COMMIT = '6598216b5bcacb0fb2176760ea2c6a6584b7c9cf'


def receipt(finished, result):  # shape of ticks/1798572686399451474.json
    return {'code_error': None, 'command': 'live-tick', 'exit_code': 0, 'started': finished - 4, 'finished': finished,
            'source_commit': COMMIT, 'result': result}


def mismatch(message='ValueError: Live warning/header asset differs from release'):
    return {'status': 'site_refresh_reconcile', 'result': {'status': 'site_refresh_error', 'error': message}}


class TickSettling(unittest.TestCase):
    def watch(self, *results, timeout=1):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / 'ticks').mkdir()
            for i, result in enumerate(results):
                (Path(tmp) / 'ticks' / f'{i}.json').write_text(json.dumps(receipt(1000 + i, result)))
            return ship.watch_tick(tmp, COMMIT, 900, timeout=timeout)

    def test_the_next_round_decides_after_a_changeover_mismatch(self):
        self.assertEqual(self.watch(mismatch(), {'status': 'idle'})['finished'], 1001)

    def test_a_stylesheet_mismatch_is_the_same_changeover(self):  # seen 17 and 25 Dec 2026
        message = 'ValueError: Live stylesheet differs from site refresh bundle'
        self.assertEqual(self.watch(mismatch(message), {'status': 'idle'})['finished'], 1001)

    def test_a_mismatch_that_lasts_two_rounds_is_refused(self):
        with self.assertRaisesRegex(RuntimeError, 'failed health gate'):
            self.watch(mismatch(), mismatch())

    def test_other_refresh_errors_are_refused_at_once(self):
        for message in ('KeyError: x', 'ValueError: Live article differs', 'RuntimeError: deployment failed'):
            with self.subTest(message=message):
                self.assertFalse(health.settling(receipt(1, mismatch(message))))
                with self.assertRaises(RuntimeError):
                    self.watch(mismatch(message), {'status': 'idle'})
