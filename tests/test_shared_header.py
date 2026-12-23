"""Offline header, full static-output delta and release manifest regressions."""
import hashlib
import json
from datetime import datetime
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import Mock, patch

from cutover.check_release import check
from news_mvp import frontpage, site
from tests.test_current_services import article

NOW = '2026-12-14T12:00:00+02:00'
ASSET = 'mvp-assets/header-data.json'


def snapshot(temperature):
    return {'helsinki': {'updated_at': NOW, 'fetched_at': 'internal',
                         'hours': [{'time': NOW, 'temperature': temperature, 'wind': 3}]},
            'oulu': {'hours': ['unused']}, 'internal': '</script><script>unexpected</script>'}


def hashes(root):
    return {p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in root.rglob('*') if p.is_file()}


class SharedHeader(unittest.TestCase):
    def test_only_shared_asset_changes_in_the_rendered_tree(self):
        jobs = [article(title, created=f'2026-09-0{i}T12:00:00+03:00') for i, title in
                enumerate(('Kaupunki kertoo uimahallista', 'Kirjaston remontti alkoi'), 1)]
        store = Mock()
        store.articles.return_value = jobs
        with tempfile.TemporaryDirectory() as work, patch.object(site, 'ClockDateTime', wraps=datetime) as clock, \
                patch('news_mvp.release_contract.media'):
            # Synthetic articles exercise the public renderer only. No publication or state DB.
            clock.now.return_value = datetime.fromisoformat(NOW)
            root = Path(work)
            site.render_site(store, root, public=True, snapshot=snapshot(2.5))
            baseline = hashes(root)
            for job in jobs:
                name = site.article_path(job) + 'index.html'
                self.assertIn(name, baseline)
                self.assertIn('NewsArticle', (root / name).read_text())
            self.assertIn('oppaat/joulumarkkinat-2026/index.html', baseline)
            for newer in (snapshot(-8), {}):
                site.render_site(store, root, public=True, snapshot=newer)
                after = hashes(root)
                self.assertEqual(after.keys(), baseline.keys())
                self.assertEqual([name for name in after if after[name] != baseline[name]], [ASSET])
            self.assertEqual(json.loads((root / ASSET).read_text()), {})
            site.render_site(store, root, public=True, snapshot=snapshot(2.5))
            self.assertEqual(hashes(root), baseline)

    def test_asset_is_allowlisted_and_malformed_cache_fails_closed(self):
        data = json.loads(frontpage.header_data(snapshot(1.5)))
        self.assertEqual(data, {'helsinki': {'updated_at': NOW, 'hours': [{'time': NOW, 'temperature': 1.5}]}})
        for bad in (None, [], {'helsinki': []}, {'helsinki': {'updated_at': 7, 'hours': [{}]}},
                    snapshot('3'), snapshot(None), snapshot(True), snapshot(float('nan')), snapshot(61)):
            self.assertEqual(json.loads(frontpage.header_data(bad)), {})

    def test_no_script_outage_and_asset_namespaces(self):
        for canonical, base in (('/', 'mvp-assets'), (None, 'assets')):
            page = site.page('Testi', '', canonical, snapshot=snapshot(2))
            self.assertEqual(page, site.page('Testi', '', canonical, snapshot={}))
            self.assertIn(f'data-url="/{base}/header-data.json" hidden', page)
            self.assertIn(site.asset_url(base, 'header.js'), page)
            self.assertNotIn('id="frontpage-data"', page)
            self.assertNotIn('°C', page)
            self.assertIn('MET Norway, CC BY 4.0', page)
            self.assertNotIn('unexpected', page)

    def test_dated_market_fallback_uses_helsinki_midnight(self):
        data = {'markets': {'date': '2026-12-07', 'rates': {'SEK': 10, 'USD': 1, 'GBP': 1}},
                'finnish_inflation': {'month': '2026M11', 'value': 2, 'updated_at': NOW}}
        before = frontpage.markets(data, datetime.fromisoformat('2026-12-14T21:59+00:00'))
        after = frontpage.markets(data, datetime.fromisoformat('2026-12-14T22:00+00:00'))
        self.assertIn('07.12.2026', before)
        self.assertIn('data-rate-until="2026-12-15T00:00:00+02:00"', before)
        self.assertIn('Valuuttakurssit eivät ole nyt saatavilla', after)
        self.assertNotIn('EUR / USD', after)
        self.assertIn('11/2026', after)

    def test_release_checker_covers_the_asset_and_rejects_tampering(self):
        # The existing image-bearing manifest binds all static files, including JSON.
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            page = site.page('Testi', '<article>Arkisto</article>', '/')
            image = (site.ROOT / 'static/images/categories/kotimaa.jpg').read_bytes()
            sha = hashlib.sha256(image).hexdigest()
            for name, value in (('index.html', page), ('uutiset/testi/index.html', page),
                                (f'mvp-assets/{sha}.jpg', image),
                                ('mvp-assets/header.js', (site.ROOT / 'static/header.js').read_bytes()),
                                (ASSET, frontpage.header_data(snapshot(5)))):
                site.atomic_write(root / name, value)
            receipt = {'files': hashes(root), 'source_commit': 'a' * 40, 'job_id': 'b' * 64,
                       'public_release_authorized': True, 'hermes_step': 5, 'origin': site.SITE_URL.rstrip('/'),
                       'ga4_id': 'G-35XERS8V6J', 'packet_sha256': 'c' * 64, 'draft_sha256': 'd' * 64,
                       'image_sha256': sha, 'new_article_files': ['uutiset/testi/index.html']}
            self.assertEqual(check(root, receipt), len(receipt['files']))
            (root / ASSET).write_text('{}')
            with self.assertRaisesRegex(ValueError, 'Release bytes changed: ' + ASSET):
                check(root, receipt)
            (root / ASSET).unlink()
            with self.assertRaisesRegex(ValueError, 'Release file set changed'):
                check(root, receipt)

    @unittest.skipUnless(shutil.which('node'), 'Node required for offline reader client checks')
    def test_clients_offline(self):
        for name in ('test_header_lookup.cjs', 'test_analytics.cjs'):
            subprocess.run(['node', 'tests/' + name], cwd=site.ROOT, check=True, timeout=15)


if __name__ == '__main__':
    unittest.main()
