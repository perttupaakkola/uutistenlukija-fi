import base64
import hashlib
import inspect
import io
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from contextlib import redirect_stderr
from pathlib import Path
from unittest.mock import patch

import news_mvp.__main__ as cli
import news_mvp.publish as p

REAL_403 = ('GitHub POST git/blobs: HTTP 403 ValueError: {"message": "You have exceeded a secondary rate limit. '
            'Please wait a few minutes before you try again."}')


def sha(data):
    return hashlib.sha1(b'blob '+str(len(data)).encode()+b'\0'+data).hexdigest()


class GitHub:
    """Fake object store: inline text in git/trees and single git/blobs."""
    def __init__(self, refuse=None, corrupt=()):
        self.calls, self.stored, self.lock = [], set(), threading.Lock()
        self.refuse, self.corrupt = list(refuse or []), set(corrupt)

    def __call__(self, path, body=None, method=None):
        with self.lock:
            self.calls.append(path)
            if path == 'git/trees':
                if self.refuse:
                    raise RuntimeError(self.refuse.pop(0))
                entries = []
                for entry in body['tree']:
                    got = sha(entry['content'].encode())
                    if entry['path'] in self.corrupt:
                        got = '0'*40
                    self.stored.add(got)
                    entries.append({'path': entry['path'], 'sha': got})
                return {'sha': 't'*40, 'tree': entries}
            if path == 'git/blobs':
                got = sha(base64.b64decode(body['content']))
                self.stored.add(got)
                return {'sha': got}
        raise AssertionError(path)


class BulkBlobUpload(unittest.TestCase):
    """23 Dec 2026, refresh 5e024b0d: 1,577 changed files, one request each, 22+ min."""

    def setUp(self):
        self.addCleanup(p.set_deadline, None)
        for name, value in (('SECONDARY_LIMIT_PAUSE_SECONDS', 0.05), ('BLOB_POSTS_PER_MINUTE', 10**7),
                            ('BLOB_POSTS_PER_MINUTE_AFTER_LIMIT', 10**7)):
            patcher = patch.object(p, name, value); patcher.start(); self.addCleanup(patcher.stop)

    def upload(self, datas, github, force=lambda s: False, reachable=frozenset(), folder=None):
        with tempfile.TemporaryDirectory() as d:
            site = Path(folder or d)/'live-site'; site.mkdir(exist_ok=True)
            with patch('news_mvp.publish.api', side_effect=github), redirect_stderr(io.StringIO()) as err:
                got = p.upload_blobs_parallel(site, datas, force, reachable)
            self.err = err.getvalue()
            return got

    def test_real_size_release_needs_few_requests(self):
        # Shape of the real release: 1,560 text pages of ~28 KB and 17 binary images.
        pages = [(f'<html>sivu {i} ä</html>' + 'x'*28000).encode() for i in range(1560)]
        images = [b'\xff\xd8\xff' + bytes([i]) * 50 for i in range(17)]
        github = GitHub()
        got = self.upload(pages + images, github)
        self.assertEqual(set(got), {sha(x) for x in pages + images})
        self.assertTrue(set(got) <= github.stored)
        self.assertEqual(github.calls.count('git/blobs'), 17)
        # Stays below GitHub's 80 content-creating requests a minute in total.
        self.assertLess(len(github.calls), 80)
        self.assertIn('Bulk upload stored 1560 of 1560', self.err)

    def test_small_release_keeps_the_per_file_path(self):
        github = GitHub()
        self.upload([b'a', b'b'], github)
        self.assertEqual(github.calls, ['git/blobs']*2)

    def test_wrong_blob_id_is_never_checkpointed_and_is_uploaded_singly(self):
        pages = [f'page {i}'.encode() for i in range(30)]
        github = GitHub(corrupt={sha(pages[3])})
        self.upload(pages, github)
        self.assertEqual(github.calls.count('git/blobs'), 1)
        self.assertIn(sha(pages[3]), github.stored)

    def test_refused_bulk_request_falls_back_to_single_files(self):
        pages = [f'page {i}'.encode() for i in range(30)]
        github = GitHub(refuse=['GitHub POST git/trees: HTTP 422 Sorry, your request timed out'])
        got = self.upload(pages, github)
        self.assertEqual(github.calls.count('git/blobs'), 30)
        self.assertTrue(set(got) <= github.stored)
        self.assertIn('continuing file by file', self.err)

    def test_secondary_limit_pauses_and_resends_the_batch(self):
        pages = [f'page {i}'.encode() for i in range(30)]
        github = GitHub(refuse=[REAL_403])
        self.upload(pages, github)
        self.assertEqual(github.calls, ['git/trees']*2)
        self.assertEqual(p._blob_pacer.pauses, 1)

    def test_deadline_defers_and_finished_batches_carry_over(self):
        pages = [f'page {i}'.encode() for i in range(250)]
        github = GitHub()
        def expiring(path, body=None, method=None):
            answer = github(path, body, method)
            p._deadline = 0  # budget ends while the first batch is in flight
            return answer
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(p.PreparationDeferred):
                self.upload(pages, expiring, folder=d)
            p.set_deadline(None)
            self.upload(pages, github, folder=d)
        self.assertEqual(github.calls, ['git/trees']*3)  # 100 before the stop, 100 + 50 after

    def test_known_files_are_skipped_and_forced_files_are_resent_once(self):
        pages = [f'page {i}'.encode() for i in range(60)]
        known = frozenset(sha(x) for x in pages[:30])
        github = GitHub()
        self.upload(pages, github, reachable=known)
        self.assertEqual(github.stored, {sha(x) for x in pages[30:]})
        with tempfile.TemporaryDirectory() as d:
            github = GitHub()
            self.upload(pages, github, folder=d)
            self.upload(pages, github, force=lambda s: True, folder=d)
        self.assertEqual(github.calls, ['git/trees']*2)


class ManualRefreshBudget(unittest.TestCase):
    def test_refresh_yields_the_lock_within_one_tick_interval(self):
        self.assertLess(p.SITE_REFRESH_BUDGET_SECONDS, 15*60)
        source = inspect.getsource(cli.main)
        self.assertIn('set_deadline(time.monotonic() + SITE_REFRESH_BUDGET_SECONDS)', source)

    def test_budget_stop_is_a_clean_result(self):
        with tempfile.TemporaryDirectory() as d:
            seen = []
            def refresh(config, path):
                seen.append(p._deadline)
                raise p.PreparationDeferred('Tick time budget reached during blob upload; resuming next tick')
            out = io.StringIO()
            with patch.object(cli, 'load_config', return_value={'state_dir': Path(d), 'backend': 'hermes'}), \
                 patch('news_mvp.frontpage.refresh_if_enabled'), patch('news_mvp.junavahti.refresh'), \
                 patch('news_mvp.publish.site_refresh', side_effect=refresh), \
                 patch.object(cli, 'require_image_library'), \
                 patch.object(sys, 'argv', ['news_mvp', 'site-refresh', '--config', 'x.json']), \
                 patch('sys.stdout', out):
                self.assertEqual(cli.main(), 0)
            self.assertIn('"status": "preparation_continues"', out.getvalue())
            self.assertLess(seen[0], time.monotonic() + 15*60)
            self.assertIsNone(p._deadline)


class ReleaseEnvironment(unittest.TestCase):
    """23 Dec 2026: a stray PYTHONPATH hid Pillow and 96 phone-sized pictures were not made."""

    def test_only_release_commands_with_pythonpath_restart(self):
        dirty = {'PYTHONPATH': '/other/python3.14/site-packages', 'HOME': '/h'}
        self.assertEqual(cli.clean_release_environment(['site-refresh', '--config', 'c'], dirty), {'HOME': '/h'})
        self.assertEqual(cli.clean_release_environment(['live-tick'], dirty), {'HOME': '/h'})
        self.assertIsNone(cli.clean_release_environment(['status'], dirty))
        self.assertIsNone(cli.clean_release_environment(['site-refresh'], {'HOME': '/h'}))

    def test_real_command_ignores_a_poisoned_pythonpath(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d)/'foreign/PIL').mkdir(parents=True)
            (Path(d)/'foreign/PIL/__init__.py').write_text('raise ImportError("foreign Pillow")')
            (Path(d)/'state').mkdir()
            config = Path(d)/'config.json'
            config.write_text(json.dumps({'enabled': True, 'backend': 'fixture',
                                          'state_dir': 'state', 'output_dir': 'site'}))
            # The held lock stops the command right after the picture check, before any network.
            with cli.single_tick(Path(d)/'state') as locked:
                self.assertTrue(locked)
                done = subprocess.run([sys.executable, '-B', '-m', 'news_mvp', 'site-refresh',
                                       '--config', str(config)], cwd=Path(p.__file__).parents[1],
                                      env={**os.environ, 'PYTHONPATH': str(Path(d)/'foreign')},
                                      capture_output=True, text=True, timeout=60)
        self.assertIn('Another tick is running', done.stderr)
        self.assertNotIn('Pillow', done.stderr)

    def test_missing_pillow_refuses_a_manual_refresh(self):
        with patch.dict(sys.modules, {'PIL': None}):
            with self.assertRaisesRegex(ValueError, 'Pillow is unavailable'):
                cli.require_image_library()


if __name__ == '__main__':
    unittest.main()
