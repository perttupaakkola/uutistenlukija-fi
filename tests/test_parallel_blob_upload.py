import base64
import hashlib
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import news_mvp.publish as p


def sha(data):
    return hashlib.sha1(b'blob '+str(len(data)).encode()+b'\0'+data).hexdigest()


class ParallelBlobUpload(unittest.TestCase):
    """4 Dec 2026: article 4b3827ed needed ~1,400 changed blobs (every article page's
    "Uusimmat" list changes); serial upload at ~58/min overran the 24 min tick budget
    on 24 of 26 articles since 2 Dec, delaying each by a tick, 3 h after a lost commit."""

    def setUp(self):
        self.addCleanup(p.set_deadline, None)
        # Real pacing (BLOB_POSTS_PER_MINUTE) is covered in test_blob_secondary_rate_limit;
        # here the fake API is instant, so lift the cap to measure concurrency.
        pacer = patch.object(p, 'BLOB_POSTS_PER_MINUTE', 10**7); pacer.start(); self.addCleanup(pacer.stop)

    def _fake_api(self, delay, calls, lock, active, peak):
        def api(path, body=None, method=None):
            data = base64.b64decode(body['content'])
            with lock:
                calls.append(sha(data)); active[0] += 1; peak[0] = max(peak[0], active[0])
            time.sleep(delay)
            with lock:
                active[0] -= 1
            return {'sha': sha(data)}
        return api

    def test_real_size_release_fits_one_tick_and_is_bounded(self):
        # 1,425 changed public files measured for the real 4b3827ed release.
        datas = [f'<html>page {i} uusimmat</html>'.encode() for i in range(1425)]
        datas += datas[:10]  # duplicate content must be uploaded once
        calls, lock, active, peak = [], threading.Lock(), [0], [0]
        with tempfile.TemporaryDirectory() as d:
            site = Path(d)/'live-site'; site.mkdir()
            with patch('news_mvp.publish.api', side_effect=self._fake_api(0.002, calls, lock, active, peak)):
                got = p.upload_blobs_parallel(site, datas, lambda s: False)
        self.assertEqual(len(calls), 1425)
        self.assertEqual(len(set(calls)), 1425)
        self.assertEqual(set(got), {sha(x) for x in datas})
        self.assertLessEqual(peak[0], p.BLOB_UPLOAD_WORKERS)
        self.assertGreater(peak[0], 1)
        # measured serial rate ~58/min overran 24 min; workers multiply it
        self.assertGreater(58 * p.BLOB_UPLOAD_WORKERS * p.TICK_BUDGET_SECONDS / 60, 1425 * 2)
        # the 4 Dec secondary-limit pacing must still fit a real release twice per tick
        patch.stopall()
        self.assertGreater(p.BLOB_POSTS_PER_MINUTE * p.TICK_BUDGET_SECONDS / 60, 1425 * 2)
        # after a limit hit stay under GitHub's documented 80 content-creating requests/min
        self.assertLessEqual(p.BLOB_POSTS_PER_MINUTE_AFTER_LIMIT, 80)

    def test_deadline_stops_parallel_upload(self):
        p.set_deadline(0)
        with tempfile.TemporaryDirectory() as d:
            site = Path(d)/'live-site'; site.mkdir()
            with patch('news_mvp.publish.api', side_effect=AssertionError('must not upload')):
                with self.assertRaises(p.PreparationDeferred):
                    p.upload_blobs_parallel(site, [b'a', b'b'], lambda s: False)

    def test_failure_propagates(self):
        with tempfile.TemporaryDirectory() as d:
            site = Path(d)/'live-site'; site.mkdir()
            with patch('news_mvp.publish.api', side_effect=RuntimeError('GitHub POST git/blobs: HTTP 422 bad')):
                with self.assertRaises(RuntimeError):
                    p.upload_blobs_parallel(site, [b'a', b'b', b'c'], lambda s: False)

    def test_prepare_commit_tree_uploads_each_blob_once(self):
        with tempfile.TemporaryDirectory() as d:
            site = Path(d)/'live-site'; site.mkdir()
            for i in range(20):
                (site/f'p{i}.html').write_text(f'page {i}')
            uploads = []
            lock = threading.Lock()
            def api(path, body=None, method=None):
                if path == 'git/blobs':
                    data = base64.b64decode(body['content'])
                    with lock: uploads.append(sha(data))
                    return {'sha': sha(data)}
                if path == 'git/trees':
                    return {'sha': 't'*40}
                if path.startswith('git/ref/'):
                    return {'object': {'sha': 'p'*40}}
                if path.startswith('git/commits/'):
                    return {'tree': {'sha': 'b'*40}}
                if path.startswith('git/trees/'):
                    return {'tree': [], 'truncated': False}
                raise AssertionError(path)
            receipt = {'files': [f'p{i}.html' for i in range(20)], 'job_id': 'x'}
            with patch('news_mvp.publish.api', side_effect=api), \
                 patch('news_mvp.publish.cmd', return_value=''):
                p.prepare_commit_tree(site, receipt)
            self.assertEqual(len(uploads), len(set(uploads)))
            self.assertGreaterEqual(len(uploads), 20)

    def test_guard_parallel_path_in_use(self):
        import inspect
        self.assertIn('upload_blobs_parallel(', inspect.getsource(p.prepare_commit_tree))


if __name__ == '__main__':
    unittest.main()
