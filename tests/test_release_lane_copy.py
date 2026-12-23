"""A code switch cannot change an active tick, and rollback retains exact bytes."""
import fcntl
import json
from pathlib import Path
import subprocess
import tempfile
import threading
import unittest
from unittest.mock import patch

from ops import release
from ops import run_released
from ops import source_edit
from news_mvp.released import git_answer


class Releases(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)
        self.repo, self.root = self.base / 'source', self.base / 'releases'
        self.repo.mkdir()
        for args in (('init', '-q'), ('config', 'user.email', 'test@example.invalid'),
                     ('config', 'user.name', 'Release test')):
            release.git(self.repo, *args)
        self.config = self.base / 'config.json'
        self.config.write_text(json.dumps({'enabled': True, 'state_dir': 'state', 'output_dir': 'output'}))
        self.policy = self.base / 'policy.json'
        self.policy.write_text('{"approved": true}')
        self.addCleanup(lambda: release.thaw_remove(self.root))

    def make(self, text):
        (self.repo / 'version.py').write_text('VERSION = ' + repr(text))
        release.git(self.repo, 'add', '.')
        release.git(self.repo, 'commit', '-qm', text)
        commit = release.git(self.repo, 'rev-parse', 'HEAD')
        return release.create(self.repo, commit, self.root, self.config, self.policy)

    def test_exact_commit_dirty_checkout_and_policy_are_isolated(self):
        first = self.make('first')
        (self.repo / 'version.py').write_text('DIRTY')
        self.policy.write_text('{"approved": false}')
        self.assertIn('first', (first / 'version.py').read_text())
        self.assertEqual(json.loads((first / 'approved-policy.json').read_text()), {'approved': True})
        manifest = release.verify(first)
        self.assertEqual(git_answer(first, ('git', 'rev-parse', 'HEAD')), manifest['source_commit'])
        self.assertEqual(git_answer(first, ('git', 'status', '--porcelain', '--untracked-files=no')), '')
        self.assertEqual(git_answer(first, ('git', 'ls-files')), 'version.py')

    def test_atomic_switch_and_rollback(self):
        first, second = self.make('first'), self.make('second')
        release.switch(self.root, first)
        release.switch(self.root, second)
        self.assertEqual((self.root / 'current').resolve(), second)
        release.rollback(self.root)
        self.assertEqual((self.root / 'current').resolve(), first)

    def test_switch_automatically_retains_three_releases(self):
        for text in ('one','two','three','four','five'):
            release.switch(self.root,self.make(text))
        self.assertEqual(len(list((self.root/'releases').iterdir())),3)

    def test_tick_during_switch_reads_one_release_and_prune_obeys_lease(self):
        first = self.make('first')
        release.switch(self.root, first)
        (self.root / 'leases').mkdir()
        with (self.root / 'leases' / first.name).open('a') as lease:
            fcntl.flock(lease, fcntl.LOCK_SH)
            resolved = (self.root / 'current').resolve()
            for text in ('second', 'third', 'fourth', 'fifth'):
                release.switch(self.root, self.make(text))
            release.prune(self.root)
            self.assertTrue(first.exists())
            self.assertIn('first', (resolved / 'version.py').read_text())
        release.prune(self.root)
        self.assertFalse(first.exists())
        self.assertEqual(len(list((self.root / 'releases').iterdir())), 3)

    def test_tampering_refuses_activation(self):
        target = self.make('first')
        file = target / 'version.py'
        file.chmod(0o644)
        file.write_text('tampered')
        with self.assertRaisesRegex(ValueError, 'Release bytes changed'):
            release.switch(self.root, target)
        self.assertFalse((self.root / 'current').exists())

    def test_failed_build_never_changes_current(self):
        target = self.make('first')
        release.switch(self.root, target)
        with patch.object(release, 'archive', side_effect=RuntimeError('archive failed')):
            self.policy.write_text('{}')
            with self.assertRaisesRegex(RuntimeError, 'archive failed'):
                release.create(self.repo, 'HEAD', self.root, self.config, self.policy)
        self.assertEqual((self.root / 'current').resolve(), target)
        self.assertEqual(list(self.root.glob('.release-*')), [])

    def test_running_wrapper_keeps_resolved_cwd_config_identity_and_lease(self):
        first, second = self.make('first'), self.make('second')
        release.switch(self.root, first)
        entered, leave = threading.Event(), threading.Event()
        results, errors = [], []
        def fake_process(command, **kwargs):
            self.assertEqual(Path(kwargs['cwd']),first)
            self.assertEqual(Path(command[-1]),first/'config.json')
            self.assertNotIn('PYTHONPATH',kwargs['env'])
            entered.set()
            self.assertTrue(leave.wait(10))
            self.assertIn('first',(Path(kwargs['cwd'])/'version.py').read_text())
            return subprocess.CompletedProcess(command,0,'{"status":"idle"}','')
        def tick():
            try:results.append(run_released.run(self.root))
            except BaseException as e:errors.append(e)
        with patch.object(run_released.subprocess,'run',side_effect=fake_process):
            thread=threading.Thread(target=tick);thread.start()
            try:
                self.assertTrue(entered.wait(10))
                release.switch(self.root,second)
                release.prune(self.root)
            finally:
                leave.set();thread.join(15)
        self.assertEqual(errors,[])
        self.assertEqual(results,[0])
        receipt=json.loads(next((self.root/'ticks').glob('*.json')).read_text())
        self.assertEqual(receipt['source_commit'],release.verify(first)['source_commit'])

    def test_edit_guard_does_not_take_the_publisher_lock(self):
        first=self.make('first')
        release.switch(self.root,first)
        code=("from pathlib import Path; import subprocess; "
              "Path('version.py').write_text('VERSION = 2'); "
              "subprocess.run(['git','add','.'],check=True); "
              "subprocess.run(['git','commit','-qm','guarded edit'],check=True)")
        with release.lock(self.base/'state/controller.lock'):
            after=source_edit.edit(self.repo,[release.PYTHON,'-B','-c',code],self.root)
        self.assertNotEqual(after,release.verify(first)['source_commit'])
        self.assertEqual((self.root/'current').resolve(),first)


if __name__ == '__main__':
    unittest.main()
