"""Destination-based proof for every reviewed alias and new-article replays."""
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
import urllib.error
from unittest.mock import patch

import test_release_v2 as base
from news_mvp import archives, hosting, slugs
from news_mvp.publish import _read_article, public_bundle
from news_mvp.release_contract import legacy_redirect_lines
from news_mvp.site import article_path, atomic_write
from news_mvp.store import database


class FrozenHashAliases(unittest.TestCase):
    def test_all_1409_exact_destinations_survive_five_new_articles(self):
        inventory = slugs.load_frozen_aliases()
        self.assertEqual(len(inventory), 1409)
        written = {source.split('/')[2]: target[1:] for source, target in inventory.items()}
        archive_rules = {f'/sivu/{number}/': f'/tuoreimmat/sivu/{number}/' for number in range(2, 47)}
        exits = ['/viimeinen/ /sivu/2/ 302'] + [
            f'/categories/{category}/viimeinen/ /categories/{category}/sivu/2/ 302'
            for category in ('kotimaa', 'kulttuuri', 'talous', 'ulkomaat')
        ] + ['/tuoreimmat/viimeinen/ /tuoreimmat/sivu/2/ 302']
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            for source, target in inventory.items():
                # Identity marker distinguishes the right story from a 200 on
                # a homepage or another article. Every destination is checked.
                atomic_write(root / target[1:] / 'index.html',
                             f'<link rel="canonical" href="https://uutistenlukija.fi{target}"><p>{source}</p>')
            baseline = None
            for number in range(6):
                if number:
                    identifier = hashlib.sha256(f'hosting-new-story-{number}'.encode()).hexdigest()
                    path = article_path({'id': identifier, 'draft': json.dumps({'title': f'Uusi uutinen {number}'})})
                    written[identifier] = path
                    atomic_write(root / path / 'index.html',
                                 f'<link rel="canonical" href="https://uutistenlukija.fi/{path}">')
                    self.assertNotIn('/uutiset/' + identifier + '/', inventory)
                aliases = slugs.frozen_aliases(written)
                lines = archives.redirect_lines(legacy_redirect_lines([], ['/' + p for p in written.values()], aliases), archive_rules) + exits
                atomic_write(root / '_redirects', '\n'.join(lines) + '\n')
                self.assertEqual(len(lines), 1460)
                if baseline is None:
                    baseline = lines
                self.assertEqual(lines, baseline)
                slugs.check_frozen_aliases(root)
                self.assertEqual(hosting.check_hosting(root)['usage']['redirects'], 1460)
                actual = {source: target for source, target, _ in map(str.split, lines) if source in inventory}
                self.assertEqual(actual, inventory)
                for source, target in actual.items():
                    self.assertIn(f'<p>{source}</p>', (root / target[1:] / 'index.html').read_text())

    def test_frozen_destination_may_not_follow_an_edited_title(self):
        source, target = next(iter(slugs.load_frozen_aliases().items()))
        with self.assertRaisesRegex(ValueError, 'destination changed'):
            slugs.frozen_aliases({source.split('/')[2]: target[1:].replace('uutiset/', 'uutiset/changed-', 1)})

    def test_new_readback_never_tries_a_hash_fallback(self):
        job = {'id': 'e' * 64, 'draft': json.dumps({'title': 'Uusi uutinen'})}
        calls = []
        def missing(url):
            calls.append(url)
            raise urllib.error.HTTPError(url, 404, 'missing', {}, None)
        with self.assertRaises(urllib.error.HTTPError):
            _read_article(job, {}, missing)
        self.assertEqual(calls, ['https://uutistenlukija.fi/' + article_path(job)])

    def test_only_exact_frozen_history_can_use_old_readback(self):
        source, target = next(iter(slugs.load_frozen_aliases().items()))
        job = {'id': source.split('/')[2]}
        calls = []
        def historical(url):
            calls.append(url)
            if url.endswith(target):
                raise urllib.error.HTTPError(url, 404, 'missing', {}, None)
            return b'historical reviewed article'
        with patch('news_mvp.publish.article_path', return_value=target[1:]):
            url, raw = _read_article(job, {}, historical)
        self.assertEqual(calls, ['https://uutistenlukija.fi' + target, 'https://uutistenlukija.fi' + source])
        self.assertEqual(url, calls[-1])
        self.assertEqual(raw, b'historical reviewed article')

    def test_real_new_bundle_has_readable_receipt_feed_and_indexnow_only(self):
        from news_mvp import indexing, official
        identifiers = set()
        # Five real temporary, reviewed releases through renderer and checker.
        for number in range(5):
            with self.subTest(replay=number):
                case = base.ReleaseV2('source_fetch')
                case.setUp()
                try:
                    case.recipe['url'] = case.url + '-' + str(number)
                    with patch.object(official, 'fetch', side_effect=case.source_fetch):
                        case.packet, _ = official.collect(case.recipe, case.state, case.now)
                    job = case.ready()
                    identifiers.add(job['id'])
                    path = article_path(job)
                    with database(case.state) as store, patch('news_mvp.publish.cmd', return_value=base.COMMIT):
                        site, receipt = public_bundle(store, job, case.state)
                    self.assertEqual(receipt['new_article_files'], [path + 'index.html'])
                    self.assertNotIn('_redirects', receipt['files'])
                    self.assertFalse((site / 'uutiset' / job['id']).exists())
                    url = 'https://uutistenlukija.fi/' + path
                    self.assertIn(url, (site / 'rss.xml').read_text())
                    self.assertIn(url, (site / 'sitemap.xml').read_text())
                    self.assertEqual(indexing.article_urls(url)[0], url)
                    refs = hosting.asset_references(site)
                    self.assertTrue(all(name in refs for name in receipt['files'] if '/versioned/' in name))
                    if number == 0:
                        mtimes = {name: (site / name).stat().st_mtime_ns for name in refs}
                        with database(case.state) as store, patch('news_mvp.publish.cmd', return_value=base.COMMIT):
                            public_bundle(store, job, case.state)
                        self.assertEqual(mtimes, {name: (site / name).stat().st_mtime_ns for name in refs})
                finally:
                    case.doCleanups()
        self.assertEqual(len(identifiers), 5)
