import base64
import hashlib
import sqlite3
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

import news_mvp.publish as p

# Exact error text from the 4 Dec 2026 15:54 UTC tick (article 705f2e8b).
REAL_403 = ('GitHub POST git/blobs: HTTP 403 ValueError: {"message": "You have exceeded a secondary rate limit. '
            'Please wait a few minutes before you try again. For more on scraping GitHub and how it may affect your '
            'rights, please review our Terms of Service (https://docs.github.com/en/site-policy/github-terms/'
            'github-terms-of-service) If you reach out t...')


def sha(data):
    return hashlib.sha1(b'blob '+str(len(data)).encode()+b'\0'+data).hexdigest()


class SecondaryRateLimit(unittest.TestCase):
    def setUp(self):
        self.addCleanup(p.set_deadline, None)
        for name, value in (('SECONDARY_LIMIT_PAUSE_SECONDS', 0.05), ('BLOB_POSTS_PER_MINUTE', 600000),
                            ('BLOB_POSTS_PER_MINUTE_AFTER_LIMIT', 600000)):
            patcher = patch.object(p, name, value); patcher.start(); self.addCleanup(patcher.stop)

    def test_real_403_mid_release_pauses_and_completes(self):
        datas = [f'<html>page {i} uusimmat</html>'.encode() for i in range(300)]
        lock, calls, state = threading.Lock(), [], {'raised': 0}
        def api(path, body=None, method=None):
            data = base64.b64decode(body['content'])
            with lock:
                calls.append(sha(data))
                # GitHub refuses the requests already in flight when the limit trips;
                # requests sent after the shared pause go through.
                if len(calls) >= 120 and state['raised'] < 4 and p._blob_pacer.pauses == 0:
                    state['raised'] += 1
                    raise RuntimeError(REAL_403)
            return {'sha': sha(data)}
        with tempfile.TemporaryDirectory() as d:
            site = Path(d)/'live-site'; site.mkdir()
            with patch('news_mvp.publish.api', side_effect=api):
                got = p.upload_blobs_parallel(site, datas, lambda s: False)
        self.assertEqual(set(got), {sha(x) for x in datas})
        self.assertEqual(p._blob_pacer.pauses, 1)  # one shared pause, not one per worker
        self.assertGreaterEqual(p._blob_pacer.interval, 60.0/600000)

    def test_persistent_limit_is_bounded(self):
        calls = []
        def api(path, body=None, method=None):
            calls.append(1); raise RuntimeError(REAL_403)
        with tempfile.TemporaryDirectory() as d:
            site = Path(d)/'live-site'; site.mkdir()
            with patch('news_mvp.publish.api', side_effect=api):
                with self.assertRaises(RuntimeError):
                    p.upload_blobs_parallel(site, [b'a'], lambda s: False, workers=1)
        self.assertEqual(len(calls), p.SECONDARY_LIMIT_PAUSES + 1)

    def test_pause_past_deadline_defers(self):
        import time
        patch.object(p, 'SECONDARY_LIMIT_PAUSE_SECONDS', 3600).start()
        self.addCleanup(patch.stopall)
        p.set_deadline(time.monotonic() + 30)
        def api(path, body=None, method=None):
            raise RuntimeError(REAL_403)
        with tempfile.TemporaryDirectory() as d:
            site = Path(d)/'live-site'; site.mkdir()
            with patch('news_mvp.publish.api', side_effect=api):
                with self.assertRaises(p.PreparationDeferred):
                    p.upload_blobs_parallel(site, [b'a'], lambda s: False, workers=1)

    def test_other_403_not_retried(self):
        calls = []
        def api(path, body=None, method=None):
            calls.append(1); raise RuntimeError('GitHub POST git/blobs: HTTP 403 Resource not accessible by integration')
        with tempfile.TemporaryDirectory() as d:
            site = Path(d)/'live-site'; site.mkdir()
            with patch('news_mvp.publish.api', side_effect=api):
                with self.assertRaises(RuntimeError):
                    p.upload_blobs_parallel(site, [b'a'], lambda s: False, workers=1)
        self.assertEqual(len(calls), 1)

    def test_exhausted_limit_does_not_burn_preparation_attempt(self):
        db = sqlite3.connect(':memory:')
        db.execute('CREATE TABLE publications (job_id TEXT, error TEXT)')
        db.execute("INSERT INTO publications VALUES ('705f2e8b', NULL)")
        class Store: pass
        store = Store(); store.db = db
        error = p.UncommittedPreparationError('RuntimeError: ' + REAL_403)
        self.assertEqual(p.upstream_outage_count(error, store, '705f2e8b'), 1)

    def test_guard_uploads_are_paced(self):
        import inspect
        self.assertIn('paced_blob_post(', inspect.getsource(p.upload_blob))


if __name__ == '__main__':
    unittest.main()
