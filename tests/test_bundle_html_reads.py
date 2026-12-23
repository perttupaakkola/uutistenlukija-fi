"""One read per HTML version, with invalidation after atomic replacement."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from news_mvp import hosting
from news_mvp.site import atomic_write


class BundleHTMLReads(unittest.TestCase):
    def test_bundle_cache_reads_each_unchanged_html_once_and_checks_replacements(self):
        from news_mvp import bundle_io
        from news_mvp.index_policy import read_signals
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'index.html'
            atomic_write(path, '<link rel="canonical" href="https://uutistenlukija.fi/">')
            original = Path.read_bytes
            calls = []
            def read(file):
                calls.append(file)
                return original(file)
            @bundle_io.cached_reads
            def operation():
                read_signals(path)
                hosting.asset_references(path.parent)
                bundle_io.read_bytes(path)
                self.assertEqual(calls.count(path), 1)
                atomic_write(path, '<p>replacement</p>')
                self.assertEqual(bundle_io.read_text(path), '<p>replacement</p>')
                self.assertEqual(calls.count(path), 2)
            with patch.object(Path, 'read_bytes', read):
                operation()
