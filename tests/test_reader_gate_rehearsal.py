"""The rehearsal's reader gate: what refuses a release, what is retried and what may be accepted."""
import json
from pathlib import Path
import subprocess
import tempfile
import unittest

from ops import rehearse


def finding(rule='contrast', refusal='new-component-fault'):
    return {'rule': rule, 'refusal': refusal, 'page': '/oppaat/', 'width': 390, 'theme': 'light', 'message': 'teksti'}


class ReaderGate(unittest.TestCase):
    def gate(self, *reports, accept=None):
        with tempfile.TemporaryDirectory() as name:
            base, calls, queue = Path(name), [], list(reports)
            snap = base / 'snap'
            for side in ('live-site', 'recorded-live-site'):
                (snap / side).mkdir(parents=True)

            def run(command, **kwargs):
                calls.append(command)
                self.slot = kwargs['env']['UUTIS_READER_SLOT']
                output = Path(command[command.index('--output') + 1])
                output.mkdir(parents=True, exist_ok=True)
                (output / 'crop.png').write_bytes(b'x')
                report = queue.pop(0)
                if report is not None:
                    findings = report
                    (output / 'report.json').write_text(json.dumps({
                        'ok': not findings, 'findings': findings, 'cases': [1], 'elapsed_seconds': 3,
                        'remaining_findings': [dict(finding('expired-promise'), already_live=True)]}))
                return subprocess.CompletedProcess(command, 0 if report == [] else 1, '', '')
            try:
                return rehearse.reader_gate(snap, base / 'evidence', base / 'cache', accept=accept, run=run), calls
            finally:
                self.crops = list((base / 'evidence').rglob('*.png'))

    def test_clean_release_passes_compared_with_live_and_leaves_no_pictures(self):
        result, calls = self.gate([])
        self.assertTrue(result['ok'])
        self.assertEqual(result['already_live'][0]['rule'], 'expired-promise')
        self.assertTrue(calls[0][calls[0].index('--old') + 1].endswith('recorded-live-site'))
        self.assertEqual(self.crops, [])
        # 23 Dec: a coding agent held the only browser slot; that must never refuse a release.
        self.assertEqual(self.slot, 'release')

    def test_worse_page_refuses_with_a_readable_reason_and_keeps_its_picture(self):
        with self.assertRaisesRegex(rehearse.RehearsalFailure, 'reader check: .*contrast.*/oppaat/'):
            self.gate([finding()])
        self.assertEqual(len(self.crops), 1)

    def test_checker_trouble_is_retried_once(self):
        result, calls = self.gate([finding('checker-failed', 'severe')], [])
        self.assertTrue(result['ok'])
        self.assertEqual(len(calls), 2)
        with self.assertRaises(rehearse.RehearsalFailure):
            self.gate([finding('checker-failed', 'severe')], [finding('checker-failed', 'severe')])
        with self.assertRaises(rehearse.RehearsalFailure):
            self.gate(None, None)

    def test_reason_accepts_lesser_findings_but_never_severe_ones(self):
        result, _ = self.gate([finding()], accept='pienempi teksti on tarkoituksella')
        self.assertEqual(result['accepted'], 'pienempi teksti on tarkoituksella')
        with self.assertRaises(rehearse.RehearsalFailure):
            self.gate([finding(), finding('nonwhite-light-surface', 'severe')], accept='reason')


if __name__ == '__main__':
    unittest.main()
