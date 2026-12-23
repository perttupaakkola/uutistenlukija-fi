"""23 Dec 2026, refresh 1c2c81d1a: a release held the whole ~930 MB site in memory twice."""
import base64
import hashlib
import io
import re
import tempfile
import threading
import tracemalloc
import unittest
from contextlib import redirect_stderr
from pathlib import Path
from unittest.mock import patch

import news_mvp.publish as p

MIB = 1024 * 1024
ROOT = Path(__file__).resolve().parents[1]


def sha(data):
    return hashlib.sha1(b'blob ' + str(len(data)).encode() + b'\0' + data).hexdigest()


class GitHub:
    """Stores what it is sent and answers like the endpoints a release preparation uses."""

    def __init__(self, reachable=()):
        self.reachable, self.uploaded, self.tree, self.lock = set(reachable), [], {}, threading.Lock()

    def __call__(self, path, body=None, method=None):
        with self.lock:
            if path == 'git/blobs':
                got = sha(base64.b64decode(body['content']))
                self.uploaded.append(got)
                return {'sha': got}
            if path == 'git/trees':
                entries = []
                for entry in body['tree']:
                    if 'content' in entry:
                        self.uploaded.append(sha(entry['content'].encode()))
                        entries.append({'path': entry['path'], 'sha': self.uploaded[-1]})
                    else:
                        self.tree[entry['path']] = entry['sha']
                return {'sha': 't' * 40, 'tree': entries}
            if path.startswith('git/trees/'):
                return {'tree': [{'type': 'blob', 'sha': s} for s in self.reachable], 'truncated': False}
            if path.startswith('git/ref/'):
                return {'object': {'sha': 'p' * 40}}
            if path.startswith('git/commits/'):
                return {'tree': {'sha': 'b' * 40}}
        raise AssertionError(path)


class ReleaseMemory(unittest.TestCase):
    def setUp(self):
        self.addCleanup(p.set_deadline, None)
        patcher = patch.object(p, 'BLOB_POSTS_PER_MINUTE', 10**7); patcher.start(); self.addCleanup(patcher.stop)

    def build(self, folder, photos, pages):
        site = Path(folder) / 'live-site'; site.mkdir()
        ids = {}
        for i in range(photos):
            data = b'\xff\xd8\xff' + i.to_bytes(4, 'big') + b'\x00\xff' * (MIB // 2)
            (site / f'k{i}.jpg').write_bytes(data); ids[f'k{i}.jpg'] = sha(data)
        for i in range(pages):
            data = f'<html>sivu {i} ä</html>'.encode()
            (site / f'p{i}.html').write_bytes(data); ids[f'p{i}.html'] = sha(data)
        return site, ids

    def prepare(self, site, ids, github, distrust=False):
        # new=, not side_effect=: a Mock would itself keep every request body in memory.
        with patch('news_mvp.publish.api', new=github), patch('news_mvp.publish.cmd', return_value=''), \
             redirect_stderr(io.StringIO()):
            tracemalloc.start()
            try:
                p.prepare_commit_tree(site, {'files': list(ids), 'job_id': 'x'}, distrust)
                return tracemalloc.get_traced_memory()[1]
            finally:
                tracemalloc.stop()

    def test_photos_already_on_github_are_never_held_in_memory(self):
        with tempfile.TemporaryDirectory() as d:
            site, ids = self.build(d, photos=48, pages=30)
            github = GitHub(s for n, s in ids.items() if n.endswith('.jpg'))
            peak = self.prepare(site, ids, github)
        self.assertLess(peak, 8 * MIB, 'a release must not hold the built site in memory')
        self.assertEqual({n: github.tree[n] for n in ids}, ids)  # every file is still in the release
        self.assertFalse(set(github.uploaded) & github.reachable)
        self.assertTrue({s for n, s in ids.items() if n.endswith('.html')} <= set(github.uploaded))

    def test_new_photos_are_uploaded_a_few_at_a_time(self):
        for distrust in (False, True):
            with tempfile.TemporaryDirectory() as d:
                site, ids = self.build(d, photos=48, pages=0)
                github = GitHub()
                peak = self.prepare(site, ids, github, distrust)
            self.assertLess(peak, 30 * MIB)  # 48 MiB of photos; four uploads in flight
            self.assertTrue(set(ids.values()) <= set(github.uploaded))

    def test_file_changed_after_it_was_listed_stops_the_release(self):
        with tempfile.TemporaryDirectory() as d:
            site, ids = self.build(d, photos=2, pages=0)
            github = GitHub()
            def changing(path, body=None, method=None):
                if path.startswith('git/trees/'):
                    return {'tree': [], 'truncated': False}
                return github(path, body, method)
            with patch.object(p, 'refresh_old_checkpoints',
                              side_effect=lambda *a, **k: (site / 'k1.jpg').write_bytes(b'\xff\xd8other')):
                with self.assertRaisesRegex(ValueError, 'blob identity mismatch'):
                    self.prepare(site, ids, changing)
            self.assertFalse(github.tree)

    def test_no_release_code_loads_every_file_at_once(self):
        # Hashing one file at a time is fine; keeping the contents of the whole list is not.
        whole = re.compile(r"(?:[\[(]|:\s*)\(\w+\s*/\s*name\)\.read_bytes\(\)\s+for name in (?:receipt\['files'\]|paths)")
        found = [f'{f.relative_to(ROOT)}: {m.group(0)}' for folder in ('news_mvp', 'ops')
                 for f in sorted((ROOT / folder).rglob('*.py')) for m in whole.finditer(f.read_text())]
        self.assertEqual(found, [], 'pass {blob id: path} instead, see publish.blob_bytes')


if __name__ == '__main__':
    unittest.main()
