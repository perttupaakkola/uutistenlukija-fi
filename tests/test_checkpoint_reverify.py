import hashlib
import json
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import news_mvp.publish as p


def sha(data):
    return hashlib.sha1(b'blob '+str(len(data)).encode()+b'\0'+data).hexdigest()


class CheckpointReverify(unittest.TestCase):
    """2 Dec 2026: refresh 528a98c4c re-uploaded the same ~1,300 blobs every tick.

    Real timings: the tick that started 21:25 UTC wrote checkpoints until 21:23-21:49,
    the next tick started 22:04 and its uploads began ~22:06, i.e. 40+ min later, past
    the 30 min trust window, so nothing carried over and every tick hit the budget.
    """

    def _setup(self, d, blobs, age_s):
        site = Path(d)/'live-site'; site.mkdir()
        ck = Path(d)/'uploaded-git-blobs'; ck.mkdir()
        for name, data in blobs.items():
            (site/name).write_bytes(data)
            (ck/sha(data)).write_text(sha(data)+'\n')
            old = time.time()-age_s; os.utime(ck/sha(data), (old, old))
        return site

    def test_previous_tick_checkpoints_confirmed_by_github_are_not_reuploaded(self):
        blobs = {f'page{i}.html': f'page {i}'.encode() for i in range(250)}
        lost = sha(blobs['page7.html'])  # GitHub no longer has this one (24 Nov case)
        queries = []

        def fake_cmd(*args):
            assert args[:3] == ('gh', 'api', 'graphql')
            query = args[-1]; queries.append(query)
            import re
            ids = re.findall(r'(b\d+):object\(oid:"([0-9a-f]{40})"\)', query)
            return json.dumps({'data': {'repository': {
                alias: (None if oid == lost else {'oid': oid}) for alias, oid in ids}}})

        with tempfile.TemporaryDirectory() as d:
            site = self._setup(d, blobs, age_s=41*60)
            with patch('news_mvp.publish.cmd', side_effect=fake_cmd):
                checked, confirmed = p.refresh_old_checkpoints(site, [sha(b) for b in blobs.values()])
            self.assertEqual((checked, confirmed), (250, 249))
            self.assertEqual(len(queries), 3)  # batched, 100 ids per request
            uploads = []
            def api(path, body=None, method=None):
                import base64
                uploads.append(path); return {'sha': sha(base64.b64decode(body['content']))}
            with patch('news_mvp.publish.api', side_effect=api):
                for data in blobs.values():
                    p.upload_blob(site, data)
            self.assertEqual(uploads, ['git/blobs'])  # only the blob GitHub lost

    def test_github_lookup_failure_falls_back_to_reupload(self):
        blobs = {'a.html': b'a', 'b.html': b'b'}
        with tempfile.TemporaryDirectory() as d:
            site = self._setup(d, blobs, age_s=41*60)
            with patch('news_mvp.publish.cmd', side_effect=RuntimeError('graphql down')):
                self.assertEqual(p.refresh_old_checkpoints(site, [sha(b) for b in blobs.values()]), (2, 0))
            uploads = []
            with patch('news_mvp.publish.api', side_effect=lambda path, body=None, method=None:
                       uploads.append(path) or {'sha': sha(b'a' if len(uploads) == 1 else b'b')}):
                p.upload_blob(site, b'a'); p.upload_blob(site, b'b')
            self.assertEqual(len(uploads), 2)

    def test_young_and_reachable_checkpoints_need_no_lookup(self):
        blobs = {'a.html': b'a', 'b.html': b'b'}
        with tempfile.TemporaryDirectory() as d:
            site = self._setup(d, {'a.html': b'a'}, age_s=60)
            (site/'b.html').write_bytes(b'b')
            with patch('news_mvp.publish.cmd', side_effect=AssertionError('no lookup')):
                self.assertEqual(p.refresh_old_checkpoints(site, [sha(b'a'), sha(b'b')],
                                                           reachable=frozenset({sha(b'b')})), (0, 0))

    def test_reverify_runs_before_uploads_unless_checkpoints_distrusted(self):
        import inspect
        src = inspect.getsource(p.prepare_commit_tree)
        self.assertIn('if not distrust_checkpoints:', src)
        self.assertLess(src.index('refresh_old_checkpoints('), src.index('sources={}'))

    def test_two_ticks_cover_a_full_site_refresh(self):
        # One tick uploads ~55 blobs/min for <=24 min; a full refresh needs ~1,400 + source.
        # Without carry-over across ticks this can never finish; the trust window alone is
        # shorter than the gap between two ticks' uploads.
        self.assertLess(p.CHECKPOINT_TRUST_SECONDS, p.TICK_BUDGET_SECONDS + 15*60)
        self.assertTrue(callable(p.refresh_old_checkpoints))


if __name__ == '__main__':
    unittest.main()
