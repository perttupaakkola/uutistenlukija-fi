"""Operator review, 23 Dec 2026: faults that would only show after the switch. Disposable repositories only."""
import json
from pathlib import Path
import subprocess
import sys
import time
import unittest
from unittest.mock import patch

from ops import release, ship, source_edit
from ops.browser_check import BrowserFailure
import test_release_lane_ship as base


class AfterTheSwitch(unittest.TestCase):
    setUp = base.Shipping.setUp
    suite_gate = base.Shipping.suite_gate
    refresh = base.Shipping.refresh
    run_ship = base.Shipping.run_ship

    def rehearsal(self, tree, commit, config, **kwargs):
        result = base.Shipping.rehearsal(self, tree, commit, config, **kwargs)
        return dict(result, policy_sha256=release.sha(kwargs['policy']))

    def commit(self, name, text, message):
        (self.repo / name).parent.mkdir(exist_ok=True)
        (self.repo / name).write_text(text)
        release.git(self.repo, 'add', '-A')
        release.git(self.repo, 'commit', '-qm', message)
        return release.git(self.repo, 'rev-parse', 'HEAD')

    def test_reviewed_policy_becomes_the_approved_one_after_a_good_release(self):
        # Otherwise every later release compares with the old policy, finds no reviews/ record
        # in its own change and is refused: one source change would end all releases.
        new = self.base / 'new-policy.json'
        new.write_text('{"source_policy_sha256": "new"}')
        def derived(tree, before, commit, config, approved, output):
            return new
        with patch.object(ship.ship_policy, 'candidate_policy', derived), \
                patch.object(ship.ship_policy, 'wait_old_policy'):
            self.assertEqual(self.run_ship()['phase'], 'complete')
        self.assertEqual(self.policy.read_text(), new.read_text())
        self.assertEqual(len(list((self.root / 'policy-history').glob('*.json'))), 1)

    def test_failed_release_leaves_the_approved_policy_alone(self):
        new = self.base / 'new-policy.json'
        new.write_text('{"source_policy_sha256": "new"}')
        def broken(*a):
            raise RuntimeError('tick failed')
        with patch.object(ship.ship_policy, 'candidate_policy', lambda *a: new), \
                patch.object(ship.ship_policy, 'wait_old_policy'), self.assertRaises(RuntimeError):
            self.run_ship(observe=broken)
        self.assertEqual(self.policy.read_text(), '{}')

    def test_edit_that_fails_its_tests_is_taken_out_of_main(self):
        before = release.git(self.repo, 'rev-parse', 'main')
        bad = self.commit('code.py', 'broken', 'bad edit')
        outcome = ship.ship_source.withdraw(self.repo, self.root, 'main', before, bad)
        self.assertEqual(release.git(self.repo, 'rev-parse', 'main'), before)
        self.assertEqual((self.repo / 'code.py').read_text(), 'v=1\n')
        # Never lost: the commit stays reachable for repair.
        self.assertEqual(release.git(self.repo, 'rev-parse', 'refs/release-lane/withdrawn/' + bad), bad)
        self.assertEqual(outcome, before)

    def test_withdrawing_keeps_work_committed_after_the_bad_edit(self):
        before = release.git(self.repo, 'rev-parse', 'main')
        bad = self.commit('code.py', 'broken', 'bad edit')
        self.commit('data/other.json', '{}', 'somebody else')
        ship.ship_source.withdraw(self.repo, self.root, 'main', before, bad)
        self.assertEqual((self.repo / 'code.py').read_text(), 'v=1\n')
        self.assertEqual((self.repo / 'data/other.json').read_text(), '{}')
        ship.ship_source.check_refusals(self.repo, self.root, 'main')

    def test_failed_edit_command_leaves_a_clean_folder_and_a_saved_patch(self):
        command = [sys.executable, '-c', "open('code.py','w').write('half');open('new.txt','w').write('x');raise SystemExit(3)"]
        with self.assertRaises(RuntimeError):
            source_edit.edit(self.repo, command, root=self.root)
        self.assertEqual(release.git(self.repo, 'status', '--porcelain'), '')
        self.assertEqual((self.repo / 'code.py').read_text(), 'v=1\n')
        saved = list((self.root / 'failed-edits').glob('*.patch'))
        self.assertEqual(len(saved), 1)
        self.assertIn('new.txt', saved[0].read_text())

    def test_slow_refresh_is_resumed_and_leaves_no_second_publisher(self):
        pid = self.base / 'pid'
        script = self.base / 'slow.py'
        script.write_text("import subprocess,sys,time\np=subprocess.Popen([sys.executable,'-c','import time;time.sleep(60)'])\n"
                          f"open({str(pid)!r},'w').write(str(p.pid))\ntime.sleep(60)\n")
        with self.assertRaises(subprocess.TimeoutExpired):
            ship.run_group([sys.executable, str(script)], timeout=2)
        time.sleep(.3)
        stat = Path('/proc') / pid.read_text() / 'stat'
        self.assertTrue(not stat.exists() or stat.read_text().split()[2] == 'Z')

    def test_brief_live_page_failure_is_checked_again_before_undoing(self):
        calls = []
        def flaky(*a):
            calls.append(1)
            if len(calls) < 3:
                raise BrowserFailure('broken images: one slow picture')
            return {'ok': True}
        self.assertTrue(ship.settled_pages(flaky, 'https://example.invalid', ['/'], pause=0)['ok'])
        self.assertEqual(len(calls), 3)
        with self.assertRaises(BrowserFailure):
            ship.settled_pages(lambda *a: (_ for _ in ()).throw(BrowserFailure('really broken')), 'x', ['/'], pause=0)


if __name__ == '__main__':
    unittest.main()
