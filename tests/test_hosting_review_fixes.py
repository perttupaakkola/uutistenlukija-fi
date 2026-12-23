"""Regression cases from the hosting release review, confined to temporary state."""
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from news_mvp import hosting, responsive, slugs
from news_mvp.editorial import digest
from news_mvp.site import article_path, atomic_write
from news_mvp.store import database


class HostingReviewFixes(unittest.TestCase):
    def add_legacy_sizes(self, root, item):
        raw = (root / item[6][1:]).read_bytes()
        for width, data in responsive._renditions(raw, (1600, 1000), (160, 640)).items():
            name = item[5]['sha256'] + '-' + str(width) + '-' + hashlib.sha256(data).hexdigest() + '.jpg'
            atomic_write(root / responsive.DIRECTORY / name, data)

    def test_historical_title_correction_keeps_exact_frozen_address(self):
        for source, target in slugs.load_frozen_aliases().items():
            job = {'id': source.split('/')[2], 'draft': {'title': 'Korjattu otsikko'}}
            self.assertEqual('/' + article_path(job), target)

    def test_publication_address_is_durable_without_changing_review_evidence(self):
        with tempfile.TemporaryDirectory() as state:
            with database(state) as store:
                job = {'id': 'e' * 64, 'draft': {'title': 'Ensimmäinen otsikko'},
                       'packet': {'kind': 'explainer'}}
                before = digest(job)
                with store.db:
                    store.record_address(job)
                self.assertEqual(digest(job), before)
                expected = article_path(store.bind_address(job))
                self.assertIn('/selittaja-', expected)
            with database(state) as store:
                job['draft']['title'] = 'Korjattu otsikko'
                self.assertEqual(article_path(store.bind_address(job)), expected)
                self.assertEqual(store.record_address(job), expected)

    def test_backfill_takes_live_canonical_instead_of_current_title(self):
        with tempfile.TemporaryDirectory() as state:
            with database(state) as store:
                store.db.execute('CREATE TABLE publications(job_id TEXT, status TEXT)')
                job = {'id': 'e' * 64, 'draft': {'title': 'Korjattu'}}
                store.db.execute("INSERT INTO jobs(id,story_key,source_url,packet,created_at,status,draft) VALUES(?,?,?,?,?,'rendered',?)",
                                 (job['id'], 'test', 'https://test.fi', '{}', '2026-12-23', json.dumps(job['draft'])))
                store.db.execute("INSERT INTO publications VALUES(?,'deployed')", (job['id'],))
                store.db.commit()
            path = 'uutiset/alkuperainen-eeeeeeeeeeee/'
            atomic_write(Path(state) / 'live-site' / path / 'index.html',
                         '<link rel="canonical" href="https://uutistenlukija.fi/' + path + '">')
            with database(state) as store:
                self.assertEqual(article_path(store.get(job['id'])), path)
                self.assertEqual(store.db.execute('SELECT path FROM article_addresses').fetchone()[0], path)

    def test_two_live_addresses_for_one_story_never_stop_the_newsroom(self):
        # Every publisher round opens this database; an old leftover page must not raise there.
        import os
        identifier = 'e' * 64
        with tempfile.TemporaryDirectory() as state:
            with database(state) as store:
                store.db.execute('CREATE TABLE publications(job_id TEXT, status TEXT)')
                store.db.execute("INSERT INTO publications VALUES(?,'deployed')", (identifier,))
                store.db.commit()
            for stamp, name in ((1_000_000, 'vanha-otsikko-'), (1_000_900, 'nykyinen-otsikko-')):
                path = 'uutiset/' + name + identifier[:12] + '/'
                page = Path(state) / 'live-site' / path / 'index.html'
                atomic_write(page, '<link rel="canonical" href="https://uutistenlukija.fi/' + path + '">')
                os.utime(page, (stamp, stamp))
            for _ in range(2):
                with database(state) as store:
                    self.assertEqual(store.addresses[identifier], 'uutiset/nykyinen-otsikko-eeeeeeeeeeee/')

    def test_retention_ledger_has_identical_bytes_on_same_utc_day(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            name = 'mvp-assets/versioned/' + 'a' * 12 + '/main.js'
            atomic_write(root / name, 'x')
            atomic_write(root / 'index.html', '<script src="/' + name + '"></script>')
            prior = hosting.capture_assets(root)
            hosting.retain_assets(root, prior, atomic_write, now=2000000.1)
            first = (root / hosting.RETENTION_FILE).read_bytes()
            hosting.retain_assets(root, hosting.capture_assets(root), atomic_write, now=2000001.8)
            self.assertEqual(first, (root / hosting.RETENTION_FILE).read_bytes())
            self.assertEqual(json.loads(first)['last_seen'][name] % 86400, 0)

    def test_missing_past_asset_is_not_fatal_but_current_is_strict(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            name = 'mvp-assets/versioned/' + 'a' * 12 + '/gone.js'
            atomic_write(root / 'index.html', '<script src="/' + name + '"></script>')
            previous = hosting.capture_assets(root)
            self.assertEqual(previous['missing'], [name])
            self.assertEqual(previous['previous'], [])
            with self.assertRaisesRegex(ValueError, 'Missing immutable asset'):
                hosting.retain_assets(root, previous, atomic_write)

    def test_new_phone_hero_offers_1280_and_legacy_640_stays_offered(self):
        import test_hosting_renditions as fixtures
        case = fixtures.HostingRenditions()
        case.setUp()
        try:
            item = case.item('red', new=True)
            queue = responsive.Renditions(case.root, atomic_write)
            queue.prepare([item])
            self.assertEqual(set(queue.available[item[5]['sha256']]), {320, 800, 1280})
            self.assertTrue(any(x.endswith(' 1280w') for x in queue.candidates(item[5], item[6], 'hero')))
            old = case.root / responsive.DIRECTORY / (item[5]['sha256'] + '-640-' + 'b' * 64 + '.jpg')
            queue.available[item[5]['sha256']][640] = old
            self.assertTrue(any(x.endswith(' 640w') for x in queue.candidates(item[5], item[6], 'lead')))
        finally:
            case.doCleanups()

    def test_capacity_recovers_old_archive_extras_for_new_hero(self):
        import test_hosting_renditions as fixtures
        case = fixtures.HostingRenditions()
        case.setUp()
        try:
            old, new = case.item('blue'), case.item('green', new=True)
            queue = responsive.Renditions(case.root, atomic_write)
            queue.prepare([old])
            self.add_legacy_sizes(case.root, old)
            queue = responsive.Renditions(case.root, atomic_write)
            with patch.object(responsive, 'MAX_RENDITION_FILES', 6):
                queue.prepare([new, old])
            self.assertEqual(set(queue.available[new[5]['sha256']]), {320, 800, 1280})
            self.assertEqual(set(queue.available[old[5]['sha256']]), {320, 800, 1280})
            self.assertEqual(queue.inventory_count, 6)
        finally:
            case.doCleanups()


    def test_receipt_exposes_capacity_warnings_and_omitted_alias_notes(self):
        import test_release_v2 as base
        from news_mvp.publish import public_bundle
        case = base.ReleaseV2('source_fetch')
        case.setUp()
        try:
            job = case.ready()
            with database(case.state) as store, patch('news_mvp.publish.cmd', return_value=base.COMMIT):
                # The site grows by a page with every guide: size the limit from the real count, so
                # the bundle always lands between the warning (80 %) and the refusal (95 %).
                _, plain = public_bundle(store, job, case.state)
                with patch.dict(hosting.LIMITS, files=round(len(plain['files']) / .87)), \
                        self.assertWarns(RuntimeWarning):
                    site, receipt = public_bundle(store, job, case.state)
                report = receipt['hosting']
                self.assertTrue(report['capacity']['warnings'])
                self.assertEqual(report['capacity']['usage']['files'], len(receipt['files']))
                omitted = report['omitted_aliases']
                self.assertEqual(len(omitted), 1409)
                self.assertTrue(all(row['reason'] for row in omitted))
        finally:
            case.doCleanups()

    def test_resumed_article_and_refresh_reproduce_all_bundle_bytes(self):
        import test_release_v2 as base
        from news_mvp.publish import public_bundle
        from news_mvp.release_contract import media
        case = base.ReleaseV2('source_fetch')
        case.setUp()
        try:
            job = case.ready()
            binding = media(json.loads(job['packet']), json.loads(job['draft']))
            with database(case.state) as store, patch('news_mvp.publish.cmd', return_value=base.COMMIT):
                store.db.execute("INSERT INTO publications(job_id,packet_sha,draft_sha,image_sha,source_commit,status) VALUES(?,?,?,?,?,'deployed')",
                                 (job['id'], digest(json.loads(job['packet'])), digest(json.loads(job['draft'])), binding['image_sha256'], base.COMMIT))
                store.db.commit()
                for refresh in (False, True):
                    with self.subTest(refresh=refresh):
                        with patch('news_mvp.hosting.time.time', return_value=2000000.1):
                            _, first = public_bundle(store, job, case.state, site_refresh=refresh)
                        with patch('news_mvp.hosting.time.time', return_value=2000001.8):
                            _, second = public_bundle(store, job, case.state, site_refresh=refresh)
                        self.assertEqual(first['files'], second['files'])
                        self.assertEqual(first, second)
        finally:
            case.doCleanups()

    def test_corrected_old_new_and_explainer_keep_all_public_routes(self):
        import contextlib
        import test_release_v2 as base
        from news_mvp import text_only, explainers
        from news_mvp.publish import public_bundle, _read_article
        from news_mvp.release_contract import media
        from cutover.check_release import check
        from news_mvp.index_policy import read_signals
        for kind in ('old', 'new', 'explainer'):
            with self.subTest(kind=kind), contextlib.ExitStack() as stack:
                case = base.ReleaseV2('source_fetch')
                case.setUp()
                stack.callback(case.doCleanups)
                if kind == 'explainer':
                    import test_explainers as fixtures
                    fixture = fixtures.Explainers()
                    packet, draft = fixture.packet(), fixture.draft()
                    draft['publication_variant'] = text_only.variant(packet)
                    explainers.capture_packet(packet, case.state)
                    with database(case.state) as store:
                        identifier, _ = store.admit(packet, case.now.isoformat())
                        store.save_draft(identifier, draft, 'test-model')
                        store.finish_review(identifier, {'approved': True, 'draft_sha256': digest(draft),
                            'publication_variant': text_only.VARIANT, 'reasons': ['Reviewed fixture']})
                        job = store.get(identifier)
                else:
                    job = case.ready()
                    packet, draft = json.loads(job['packet']), json.loads(job['draft'])
                expected = article_path(job)
                if kind == 'old':
                    expected = 'uutiset/alkuperainen-julkaistu-otsikko-' + job['id'][:12] + '/'
                    stack.enter_context(patch.object(slugs, 'load_frozen_aliases', return_value={
                        '/uutiset/' + job['id'] + '/': '/' + expected}))
                with database(case.state) as store, patch('news_mvp.publish.cmd', return_value=base.COMMIT):
                    base.ensure_table(store)
                    binding = media(packet, draft)
                    store.db.execute("INSERT INTO publications(job_id,packet_sha,draft_sha,image_sha,source_commit,status) VALUES(?,?,?,?,?,'deployed')",
                        (job['id'], digest(packet), digest(draft), binding['image_sha256'], base.COMMIT))
                    store.db.commit()
                    site, _ = public_bundle(store, job, case.state, site_refresh=True)
                    before_feed = (site / 'rss.xml').read_text()
                    before_map = (site / 'sitemap.xml').read_text()
                    draft['title'] = 'Korjattu otsikko kertoo saman uutisen'
                    store.save_draft(job['id'], draft, 'reviewed-title-correction')
                    review = {'approved': True, 'draft_sha256': digest(draft), 'reasons': ['Reviewed title correction']}
                    if kind == 'explainer':
                        review['publication_variant'] = text_only.VARIANT
                    store.finish_review(job['id'], review)
                    store.db.execute('UPDATE publications SET draft_sha=? WHERE job_id=?', (digest(draft), job['id']))
                    store.db.commit()
                    corrected = store.get(job['id'])
                    self.assertEqual(article_path(corrected), expected)
                    site, receipt = public_bundle(store, corrected, case.state, site_refresh=True)
                    self.assertEqual(check(site, receipt), len(receipt['files']))
                    page = site / expected / 'index.html'
                    self.assertIn(draft['title'], page.read_text())
                    url = 'https://uutistenlukija.fi/' + expected
                    self.assertEqual(read_signals(page).canonicals, [url])
                    self.assertIn(url, before_feed)
                    self.assertIn(url, (site / 'rss.xml').read_text())
                    self.assertEqual(before_map, (site / 'sitemap.xml').read_text())
                    self.assertEqual(_read_article(corrected, binding, lambda u: page.read_bytes())[0], url)
                    if kind == 'old':
                        self.assertIn('/uutiset/' + job['id'] + '/ /' + expected + ' 301',
                                      (site / '_redirects').read_text())
                    if kind == 'explainer':
                        self.assertIn('/selittaja-', expected)

    def test_retired_archive_sizes_survive_cached_pages_then_expire(self):
        import test_hosting_renditions as fixtures
        case = fixtures.HostingRenditions()
        case.setUp()
        try:
            old = case.item('blue')
            queue = responsive.Renditions(case.root, atomic_write)
            queue.prepare([old])
            self.add_legacy_sizes(case.root, old)
            queue = responsive.Renditions(case.root, atomic_write)
            files = list(queue.available[old[5]['sha256']].values())
            atomic_write(case.root / 'index.html', ''.join(str(p.relative_to(case.root)) for p in files))
            previous = hosting.capture_assets(case.root)
            hosting.retain_assets(case.root, previous, atomic_write)
            new = case.item('green', new=True)
            queue = responsive.Renditions(case.root, atomic_write)
            with patch.object(responsive, 'MAX_RENDITION_FILES', 326):
                queue.prepare([new, old])
            self.assertTrue(queue.retired)
            self.assertTrue(all(path.exists() for path in files))
            self.assertTrue(any(x.endswith(' 1280w') for x in queue.candidates(old[5], old[6], 'hero')))
            self.assertFalse(any(x.endswith(' 160w') for x in queue.candidates(old[5], old[6], 'portal-teaser__thumb')))
            retired = set(queue.retired)
            thumb = queue.available[old[5]['sha256']][320]
            atomic_write(case.root / 'index.html', ' '.join(p.relative_to(case.root).as_posix() for p in files if p.name not in retired))
            hosting.retain_assets(case.root, previous, atomic_write)
            self.assertTrue(all(path.exists() for path in files))
            current = hosting.capture_assets(case.root)
            import time
            hosting.retain_assets(case.root, current, atomic_write, now=time.time() + 15 * 86400)
            self.assertTrue(thumb.exists())
            self.assertTrue(all(not path.exists() for path in files if path.name in retired))
            self.assertTrue(all(path.exists() for path in files if path.name not in retired))
        finally:
            case.doCleanups()

    def test_missing_current_rendition_is_recreated_from_exact_original(self):
        import test_hosting_renditions as fixtures
        case = fixtures.HostingRenditions()
        case.setUp()
        try:
            item = case.item('blue')
            queue = responsive.Renditions(case.root, atomic_write)
            queue.prepare([item])
            path = queue.available[item[5]['sha256']][1280]
            original = path.read_bytes()
            atomic_write(case.root / 'index.html', str(path.relative_to(case.root)))
            path.unlink()
            previous = hosting.capture_assets(case.root)
            self.assertEqual(previous['missing'], [str(path.relative_to(case.root))])
            hosting.retain_assets(case.root, previous, atomic_write)
            self.assertEqual(path.read_bytes(), original)
        finally:
            case.doCleanups()

    def test_address_rolls_back_with_failed_publication_admission(self):
        with tempfile.TemporaryDirectory() as state, database(state) as store:
            job = {'id': 'e' * 64, 'draft': {'title': 'Ensimmäinen otsikko'}}
            with self.assertRaises(RuntimeError):
                with store.db:
                    store.record_address(job)
                    raise RuntimeError('failed transaction')
            self.assertIsNone(store.db.execute('SELECT path FROM article_addresses').fetchone())

    def test_public_render_before_recording_keeps_the_rendered_address(self):
        import test_release_v2 as base
        from news_mvp.site import render_site
        case = base.ReleaseV2('source_fetch')
        case.setUp()
        try:
            job = case.ready()
            expected = article_path(job)
            with database(case.state) as store:
                render_site(store, case.root / 'preview-bundle', case.state, public=True)
                draft = json.loads(job['draft'])
                draft['title'] = 'Korjattu otsikko'
                store.save_draft(job['id'], draft, 'test-model')
                self.assertEqual(article_path(store.get(job['id'])), expected)
        finally:
            case.doCleanups()

    def test_rendition_eviction_preserves_the_whole_fourteenth_utc_day(self):
        import time
        import test_hosting_renditions as fixtures
        case = fixtures.HostingRenditions()
        case.setUp()
        try:
            old = case.item('blue')
            queue = responsive.Renditions(case.root, atomic_write)
            queue.prepare([old])
            self.add_legacy_sizes(case.root, old)
            queue = responsive.Renditions(case.root, atomic_write)
            extras = [queue.available[old[5]['sha256']][width] for width in (160, 640)]
            day = int(time.time() // 86400) * 86400
            atomic_write(case.root / hosting.RETENTION_FILE, json.dumps({'schema_version': 1,
                'last_seen': {path.relative_to(case.root).as_posix(): day for path in extras}}))
            new = case.item('green', new=True)
            queue = responsive.Renditions(case.root, atomic_write)
            with patch.object(responsive, 'MAX_RENDITION_FILES', 6), \
                    patch('news_mvp.responsive.time.time', return_value=day + 14.5 * 86400):
                queue.prepare([new, old])
            self.assertTrue(all(path.exists() for path in extras))
        finally:
            case.doCleanups()
