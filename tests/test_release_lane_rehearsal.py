"""Rehearsal fails closed, leaves live inputs unchanged, and cleans every scratch run."""
import json
from pathlib import Path
import sqlite3
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from ops import rehearse, release
from ops.browser_check import BrowserFailure, check_metrics, check_pages
from ops.rehearsal_worker import failure


class RehearsalGates(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)
        self.config = self.base / 'config.json'
        self.config.write_text(json.dumps({'state_dir': str(self.base / 'live')}))
        self.live = self.base / 'live'
        self.live.mkdir()
        self.policy = self.live / 'steady-state-policy.json'
        self.policy.write_text('{"enabled":true}')
        self.receipt = self.base / 'receipt.json'

    def invoke(self, phase, reason):
        def fake_snapshot(source, target):
            target.mkdir()
            (target / 'steady-state-policy.json').write_bytes(self.policy.read_bytes())
            return 'fence', 7
        def fake_worker(command, **kwargs):
            scratch = Path(command[6])
            (scratch / 'worker-result.json').write_text(json.dumps({
                'ok': False, 'phase': phase, 'reason': phase + ': ' + reason}))
            return subprocess.CompletedProcess(command, 1, '', '')
        with patch.object(rehearse, 'git', return_value='c'*40), \
                patch.object(rehearse, 'archive', side_effect=lambda r,c,p:p.mkdir()), \
                patch.object(rehearse, 'snapshot', side_effect=fake_snapshot), \
                patch.object(rehearse.subprocess, 'run', side_effect=fake_worker):
            return rehearse.rehearse(self.base, 'candidate', self.config, receipt=self.receipt,
                                    scratch_parent=self.base)

    def test_each_worker_failure_keeps_exact_reason_and_cleans_scratch(self):
        for phase, reason in (
                ('authorize', 'Combined source policy is not explicitly approved'),
                ('render', 'missing reviewed image'),
                ('in-flight', 'Missing exact text-only policy'),
                ('dry tick', 'model call blocked'),
                ('contract', 'Release bytes changed: index.html')):
            with self.subTest(phase=phase):
                result = self.invoke(phase, reason)
                self.assertFalse(result['ok'])
                self.assertEqual(result['reason'], phase + ': ' + reason)
                self.assertEqual(list(self.base.glob('uutis-rehearse-*')), [])
                self.assertEqual(self.policy.read_text(), '{"enabled":true}')

    def test_reported_tick_failures_and_nested_refreshes_are_fatal(self):
        for result in ({'status':'failed'}, {'status':'publication_blocked'},
                       {'status':'image_pending'}, {'status':'unknown_failed_outcome'},
                       {'status':'site_refresh_reconcile','result':{'status':'site_refresh_error','error':'bad'}}):
            with self.subTest(result=result), self.assertRaises(ValueError):
                failure(result, 'dry tick')

    def test_sqlite_backup_is_independent_and_original_is_unchanged(self):
        original, copied = self.base / 'live.sqlite', self.base / 'copy.sqlite'
        with sqlite3.connect(original) as db:
            db.execute('create table jobs(id,status)')
            db.execute("insert into jobs values(1,'ready')")
        before = original.read_bytes()
        rehearse.sqlite_backup(original, copied)
        with sqlite3.connect(copied) as db:
            db.execute("update jobs set status='rendered'")
        self.assertEqual(original.read_bytes(), before)

    def test_snapshot_budget_stops_and_cleans(self):
        with sqlite3.connect(self.live / 'jobs.sqlite') as db:
            db.execute('create table jobs(id)')
        with rehearse.workspace(self.base) as scratch:
            with self.assertRaisesRegex(rehearse.RehearsalFailure, 'byte budget'):
                rehearse.snapshot(self.live, scratch / 'state', budget=1)
        self.assertEqual(list(self.base.glob('uutis-rehearse-*')), [])

    def test_guard_blocks_network_subprocess_model_escape_and_live_writes(self):
        sentinel = self.live / 'sentinel'
        sentinel.write_text('unchanged')
        script = """
import json,sys,socket,subprocess
from pathlib import Path
from ops.rehearsal_worker import install_guards,Blocked
install_guards(Path(sys.argv[1]),1024**3)
actions=[lambda:socket.create_connection(('127.0.0.1',9)),
lambda:subprocess.run(['/bin/true']),lambda:Path(sys.argv[2]).write_text('BAD'),
lambda:Path(sys.argv[2]).unlink()]
for action in actions:
 try:action()
 except Blocked:continue
 raise SystemExit('operation escaped guard')
print('all blocked')
"""
        with rehearse.workspace(self.base) as scratch:
            result = subprocess.run([release.PYTHON, '-B', '-c', script, str(scratch), str(sentinel)],
                                    cwd=Path(__file__).resolve().parent.parent, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('all blocked', result.stdout)
        self.assertEqual(sentinel.read_text(), 'unchanged')


class BrowserGates(unittest.TestCase):
    def test_each_page_failure(self):
        valid = {'width':390,'scrollWidth':390,'background':'rgb(255, 255, 255)',
                 'rootBackground':'rgb(255, 255, 255)','brokenImages':[]}
        check_metrics(valid, [], 'guide 390 dark')
        for changes, errors, message in (
                ({}, ['ReferenceError'], 'script errors'),
                ({'scrollWidth':600}, [], 'sideways overflow'),
                ({'background':'rgb(0, 0, 0)'}, [], 'background is not white'),
                ({'brokenImages':['/missing.jpg']}, [], 'broken images')):
            with self.subTest(message=message), self.assertRaisesRegex(BrowserFailure, message):
                check_metrics(dict(valid, **changes), errors, 'guide 390 dark')

    def test_missing_route_is_not_silently_skipped(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaisesRegex(BrowserFailure, 'missing browser route'):
                check_pages(Path(tmp), ['/oppaat/'])


if __name__ == '__main__':
    unittest.main()
