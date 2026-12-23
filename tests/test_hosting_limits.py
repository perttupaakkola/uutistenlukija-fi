"""Final-bundle thresholds and cache safety, entirely in temporary directories."""
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from news_mvp import hosting
from news_mvp.site import atomic_write


class HostingLimits(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def put(self, name, text='x', age=0):
        path = self.root / name
        atomic_write(path, text)
        os.utime(path, (2000000 - age, 2000000 - age))
        return path

    def test_final_redirect_file_includes_late_archive_rules(self):
        self.put('_redirects', '# comment\n\n' + ''.join(f'/old/{n}/ /new/{n}/ 301\n' for n in range(1899)))
        with self.assertWarnsRegex(RuntimeWarning, 'redirects: 1899/2000'):
            self.assertEqual(hosting.check_hosting(self.root)['usage']['redirects'], 1899)
        with (self.root / '_redirects').open('a') as stream:
            stream.write('/viimeinen/ /tuoreimmat/sivu/2/ 302\n')
        with self.assertRaisesRegex(ValueError, 'redirects: 1900/2000'):
            hosting.check_hosting(self.root)

    def test_all_thresholds_and_total_size_report(self):
        self.put('_headers', ''.join(f'/p{n}\n  X-Test: value\n' for n in range(80)))
        with self.assertWarnsRegex(RuntimeWarning, 'header_rules: 80/100'):
            report = hosting.check_hosting(self.root)
        self.assertIsNone(report['limits']['total_size'])
        self.assertEqual(report['usage']['total_size'], (self.root / '_headers').stat().st_size)
        self.put('_headers', ''.join(f'/p{n}\n  X-Test: value\n' for n in range(95)))
        with self.assertRaisesRegex(ValueError, 'header_rules: 95/100'):
            hosting.check_hosting(self.root)
        self.put('_headers', '')
        path = self.put('large.jpg')
        with path.open('wb') as stream:
            stream.truncate(25 * 1024 * 1024 * 95 // 100)
        with self.assertRaisesRegex(ValueError, 'largest_file:'):
            hosting.check_hosting(self.root)
        path.unlink()
        with patch.dict(hosting.LIMITS, files=20):
            for index in range(18):
                self.put(str(index))
            with self.assertRaisesRegex(ValueError, 'files: 19/20'):
                hosting.check_hosting(self.root)

    def test_dynamic_and_line_lengths_are_bounded(self):
        self.put('_redirects', ''.join(f'/p{n}/* /x/:splat 301\n' for n in range(95)))
        with self.assertRaisesRegex(ValueError, 'dynamic_redirects: 95/100'):
            hosting.check_hosting(self.root)
        self.put('_redirects', '/' + 'x' * 950 + ' /y 301\n')
        with self.assertRaisesRegex(ValueError, 'redirect_line_chars:'):
            hosting.check_hosting(self.root)
        self.put('_redirects', '')
        self.put('_headers', '/x\n  X-Test: ' + 'x' * 1900)
        with self.assertRaisesRegex(ValueError, 'header_line_chars:'):
            hosting.check_hosting(self.root)

    def test_current_previous_and_fourteen_day_references_survive(self):
        current = 'mvp-assets/versioned/' + 'a' * 12 + '/main.js'
        previous = 'mvp-assets/versioned/' + 'b' * 12 + '/main.css'
        recent = 'mvp-assets/versioned/' + 'c' * 12 + '/other.js'
        stale = 'mvp-assets/versioned/' + 'd' * 12 + '/old.js'
        for name in (current, previous, recent, stale):
            self.put(name, age=20 * 86400)
        original = self.put('mvp-assets/' + 'e' * 64 + '.jpg', age=20 * 86400)
        self.put('index.html', f'<script src="/{previous}"></script>')
        old = hosting.capture_assets(self.root)
        old['last_seen'][recent] = 2000000 - 13 * 86400
        self.put('index.html', f'<script src="/{current}"></script>')
        result = hosting.retain_assets(self.root, old, atomic_write, now=2000000)
        self.assertEqual(result['removed'], [stale])
        for name in (current, previous, recent):
            self.assertTrue((self.root / name).is_file())
        self.assertTrue(original.is_file())
        next_release = hosting.capture_assets(self.root)
        hosting.retain_assets(self.root, next_release, atomic_write, now=2000000 + 15 * 86400)
        self.assertFalse((self.root / previous).exists())
        self.assertFalse((self.root / recent).exists())
        self.assertTrue((self.root / current).exists())

    def test_nested_imports_and_fresh_correction_keep_old_dependencies(self):
        css = 'mvp-assets/versioned/' + 'a' * 12 + '/main.css'
        child = 'mvp-assets/versioned/' + 'a' * 12 + '/child.css'
        self.put(css, '@import "child.css";')
        self.put(child, 'body {}')
        self.put('index.html', f'<link href="/{css}">')
        previous = hosting.capture_assets(self.root)
        correction = self.root / 'correction'
        correction.mkdir()
        atomic_write(correction / 'index.html', f'<link href="/{css}">')
        hosting.retain_assets(correction, previous, atomic_write, now=2000000, previous_root=self.root)
        self.assertEqual(hosting.asset_references(correction), {css, child})

    def test_unused_renditions_age_out_but_originals_survive(self):
        name = 'mvp-assets/responsive/' + 'a' * 64 + '-160-' + 'b' * 64 + '.jpg'
        old = self.put(name, age=20 * 86400)
        hosting.retain_assets(self.root, {'previous': [], 'last_seen': {}}, atomic_write, now=2000000)
        self.assertFalse(old.exists())
