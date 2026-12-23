"""Exercise real switches with offline test/refresh/readback boundaries."""
import json
from pathlib import Path
import tempfile
import threading
import unittest

from ops import rehearse, release, ship


class Shipping(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)
        self.repo, self.root, self.state = [self.base / name for name in ('repo', 'root', 'state')]
        self.repo.mkdir(); self.state.mkdir()
        for args in (('init','-q','-b','main'), ('config','user.email','test@example.invalid'),
                     ('config','user.name','Ship test')):
            release.git(self.repo, *args)
        (self.repo / 'code.py').write_text('v=1\n')
        release.git(self.repo,'add','.')
        release.git(self.repo,'commit','-qm','base')
        self.policy = self.state / 'steady-state-policy.json'
        self.policy.write_text('{}')
        import sqlite3
        with sqlite3.connect(self.state / 'jobs.sqlite') as db:
            db.execute('create table jobs(id,status)')
        self.cfg = self.base / 'config.json'
        self.cfg.write_text(json.dumps({'state_dir':str(self.state),'output_dir':str(self.base / 'output')}))
        self.old = release.create(self.repo,'main',self.root,self.cfg,self.policy)
        release.switch(self.root,self.old)
        release.git(self.repo,'checkout','-qb','feature')
        (self.repo / 'code.py').write_text('v=2\n')
        release.git(self.repo,'add','.')
        release.git(self.repo,'commit','-qm','feature')
        release.git(self.repo,'checkout','-q','main')
        self.addCleanup(lambda: release.thaw_remove(self.root))
        self.calls = []

    def suite_gate(self, tree, short, log):
        self.calls.append('tests')
        # Proof that testing never owns the publisher lock.
        with release.lock(self.state / 'controller.lock', blocking=False):
            pass
        return {'ok':True}

    def rehearsal(self, tree, commit, config, **kwargs):
        self.calls.append('rehearsal')
        with release.lock(self.state / 'controller.lock', blocking=False):
            pass
        return {'ok':True,'commit':commit,'state_fingerprint':rehearse.fingerprint(self.state),
                'worker':{'pages':['/']},'policy_sha256':release.sha(self.policy),
                'config_sha256':release.sha(self.cfg)}

    def refresh(self, root, commit, **kwargs):
        self.calls.append(('refresh',commit,kwargs.get('request')))
        return {'status':'deployed'}

    def run_ship(self, **kwargs):
        options = dict(execute=True, tests=self.suite_gate, rehearsal=self.rehearsal,
                       refresh_site=self.refresh, observe=lambda *a:{'status':'idle'},
                       pages=lambda *a:{'ok':True})
        options.update(kwargs)
        return ship.ship(self.repo,'feature',self.root,self.cfg,**options)

    def test_preparation_does_not_activate(self):
        result = self.run_ship(execute=False)
        self.assertEqual(result['phase'],'prepared')
        self.assertEqual((self.root / 'current').resolve(),self.old)
        self.assertFalse(any(isinstance(c,tuple) for c in self.calls))

    def test_concurrent_ships_have_one_owner(self):
        entered, leave = threading.Event(), threading.Event()
        errors = []
        def delayed(*args):
            entered.set()
            self.assertTrue(leave.wait(10))
            return self.suite_gate(*args)
        def first():
            try:self.run_ship(tests=delayed)
            except BaseException as e:errors.append(e)
        thread = threading.Thread(target=first)
        thread.start()
        try:
            self.assertTrue(entered.wait(10))
            with self.assertRaises(BlockingIOError):
                self.run_ship()
        finally:
            leave.set();thread.join(20)
        self.assertFalse(thread.is_alive())
        self.assertEqual(errors,[])
        self.assertEqual(sum(isinstance(c,tuple) for c in self.calls),1)

    def test_interruption_after_switch_resumes_without_retesting(self):
        def interrupted(*a,**k):raise KeyboardInterrupt()
        with self.assertRaises(KeyboardInterrupt):
            self.run_ship(refresh_site=interrupted)
        active = (self.root / 'current').resolve()
        self.assertNotEqual(active,self.old)
        self.calls.clear()
        result = self.run_ship()
        self.assertEqual(result['phase'],'complete')
        self.assertNotIn('tests',self.calls)
        self.assertNotIn('rehearsal',self.calls)
        self.assertEqual((self.root / 'current').resolve(),active)

    def test_main_moving_retries_outside_publisher_lock(self):
        count = []
        def moving(*args):
            count.append(1)
            if len(count)==1:
                (self.repo / 'main.py').write_text('new main\n')
                release.git(self.repo,'add','.')
                release.git(self.repo,'commit','-qm','main moved')
            return self.suite_gate(*args)
        result = self.run_ship(tests=moving)
        self.assertEqual(len(count),2)
        self.assertEqual(result['phase'],'complete')
        self.assertEqual(release.git(self.repo,'rev-parse','refs/release-lane/candidates/'+result['commit']),
                         result['commit'])

    def test_failed_tick_and_pages_restore_code_and_refresh_old_bundle(self):
        def bad(*a):raise RuntimeError('health gate failed')
        with self.assertRaisesRegex(RuntimeError,'health gate failed'):
            self.run_ship(pages=bad)
        self.assertEqual((self.root / 'current').resolve(),self.old)
        refreshes = [c for c in self.calls if isinstance(c,tuple)]
        self.assertEqual(len(refreshes),2)
        self.assertNotEqual(refreshes[0][2],refreshes[1][2])
        self.assertEqual(refreshes[-1][1],release.verify(self.old)['source_commit'])

    def test_failed_tick_receipts_and_nested_failures(self):
        for result in ({'status':'failed'}, {'status':'site_refresh_reconcile','result':{'status':'failed'}},
                       {'status':'idle','source_errors':['source unavailable']}):
            with self.subTest(result=result), self.assertRaises(RuntimeError):
                ship.tick_ok({'exit_code':0,'result':result})
        with self.assertRaisesRegex(RuntimeError,'exited 1'):
            ship.tick_ok({'exit_code':1,'result':{'status':'idle'}})

    def test_tick_failure_rolls_back_before_checking_live_pages(self):
        def bad(*a):raise RuntimeError('next tick crashed')
        def pages(*a):self.fail('page gate ran after a failed tick')
        with self.assertRaisesRegex(RuntimeError,'next tick crashed'):
            self.run_ship(observe=bad,pages=pages)
        self.assertEqual((self.root/'current').resolve(),self.old)

    def test_interrupted_rollback_resumes_the_old_refresh(self):
        def bad(*a):raise RuntimeError('bad pages')
        count=[]
        def refresh(*a,**k):
            count.append(1)
            if len(count)==2:raise KeyboardInterrupt()
            return self.refresh(*a,**k)
        with self.assertRaises(KeyboardInterrupt):
            self.run_ship(pages=bad,refresh_site=refresh)
        self.assertEqual((self.root/'current').resolve(),self.old)
        self.calls.clear()
        with self.assertRaisesRegex(RuntimeError,'rolled back successfully'):
            self.run_ship()
        self.assertNotIn('tests',self.calls)
        self.assertEqual((self.root/'current').resolve(),self.old)


    def test_another_jobs_browser_cannot_fail_the_release_tests(self):
        from unittest import mock
        from ops import reader_check
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(ship.subprocess, 'run') as run:
            run.return_value.returncode = 0
            for short in (True, False):
                ship.test_candidate(Path(tmp), short, Path(tmp) / 'tests.log')
                with mock.patch.dict('os.environ', run.call_args.kwargs['env'], clear=True):
                    tests = reader_check.slot_path()
                paths = {tests}
                for name in ('work', 'release', 'nightly'):
                    with mock.patch.dict('os.environ', {'UUTIS_READER_SLOT': name}):
                        paths.add(reader_check.slot_path())
                self.assertEqual(len(paths), 4)


if __name__ == '__main__':
    unittest.main()
