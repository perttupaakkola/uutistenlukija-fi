"""Offline publication identity, immutable receipt and scheduling checks."""
import hashlib
import json
import tempfile
import unittest
from datetime import timedelta
from pathlib import Path
from unittest.mock import Mock, patch

from news_mvp import junavahti as j, junavahti_release as release, site
from news_mvp.editorial import digest
from news_mvp.release_contract import deployment_record
from test_junavahti import DAY, NOW, STATIONS, fixture


class ProductRelease(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.state = Path(work.name)
        self.output = self.state / 'output'
        self.today = j.refresh(self.state, NOW, Mock(side_effect=[fixture(), STATIONS]))
        self.config = {'enabled': True, 'backend': 'hermes', 'state_dir': self.state,
                       'authorization_mode': 'steady_state', 'frontpage_snapshots': True,
                       'discovery': {'family': 'news-reviewed-v2'}}
        self.store = Mock()
        self.anchor = self.store.db.execute.return_value.fetchone
        self.anchor.return_value = {'packet': json.dumps({'fixture': False})}
        self.source = 'a' * 40
        self.job = 'b' * 64

    def bundle(self):
        j.build(self.output, self.state, site.page)
        return {str(path.relative_to(self.output)): path.read_bytes()
                for path in self.output.rglob('*') if path.is_file()}

    def artifact(self, data):
        files = {path: hashlib.sha256(raw).hexdigest() for path, raw in data.items()}
        # A legacy, image-bearing article bundle uses the same files manifest.
        receipt = {'files': files, 'source_commit': self.source, 'job_id': self.job,
                   'public_release_authorized': True, 'hermes_step': 5, 'origin': j.ORIGIN,
                   'ga4_id': 'G-35XERS8V6J', 'packet_sha256': 'c' * 64, 'draft_sha256': 'd' * 64,
                   'image_sha256': 'e' * 64, 'new_article_files': ['uutiset/test/index.html']}
        deployment = {'id': 'offline', 'url': 'https://example.invalid/', 'environment': 'production',
                      'latest_stage': {'status': 'success'},
                      'deployment_trigger': {'metadata': {'commit_hash': 'f' * 40}}}
        return deployment_record(receipt, deployment, 'f' * 40)

    def test_digest_ignores_fetch_and_shell_clocks_and_api_order_but_tracks_data(self):
        ident = release.snapshot_digest(self.state)
        files = self.artifact(self.bundle())['junavahti_files']
        self.assertEqual(ident, release.product_digest(files))
        files[release.PAGE] = 'a' * 64
        self.assertEqual(ident, release.product_digest(files))
        reordered = list(reversed(fixture()))
        again = j.refresh(self.state, NOW + timedelta(hours=1),
                          Mock(side_effect=[reordered, list(reversed(STATIONS))]))
        self.assertNotEqual(again['fetched_at'], self.today['fetched_at'])
        self.assertEqual(release.snapshot_digest(self.state), ident)
        reordered[-1]['timeTableRows'][-1]['differenceInMinutes'] = 5
        j.refresh(self.state, NOW + timedelta(hours=2), Mock(side_effect=[reordered, STATIONS]))
        self.assertNotEqual(release.snapshot_digest(self.state), ident)
        self.assertEqual(release.refresh_id(self.source, self.job, None),
                         digest({'release_kind': 'site_refresh', 'source_commit': self.source,
                                 'anchor_job_id': self.job}))

    def test_no_live_data_queries_for_fixtures_outages_stale_days_or_unapproved_modes(self):
        with patch.object(j, 'yesterday', return_value=DAY):
            for override in ({'enabled': False}, {'backend': 'fixture'}, {'authorization_mode': 'migration'},
                             {'frontpage_snapshots': False}, {'discovery': {}}):
                self.assertFalse(release.due({**self.config, **override}, self.store, self.today))
            for bad in (None, {**self.today, 'date': '2026-12-07'}, {**self.today, 'method': j.LEGACY_METHOD}):
                self.assertFalse(release.due(self.config, self.store, bad))
            self.store.db.execute.assert_not_called()
            self.assertTrue(release.due(self.config, self.store, self.today))
            self.anchor.return_value = None
            self.assertFalse(release.due(self.config, self.store, self.today))
            self.anchor.return_value = {'packet': '{"fixture":true}'}
            self.assertFalse(release.due(self.config, self.store, self.today))
            self.anchor.return_value = {'packet': '{"fixture":false}'}
            with self.assertLogs(j.LOG, level='WARNING'):
                old = j.refresh(self.state, NOW + timedelta(hours=1), Mock(side_effect=OSError()))
            self.assertFalse(release.due(self.config, self.store, old))

    def test_artifact_readback_is_bound_to_dispatched_day_across_rollover(self):
        data = self.bundle()
        live = self.artifact(data)
        urls = {j.ORIGIN + (j.PATH if path == release.PAGE else '/' + path): raw
                for path, raw in data.items()}
        ident = release.snapshot_digest(self.state)
        row = {'source_commit': self.source, 'anchor_job_id': self.job,
               'id': release.refresh_id(self.source, self.job, ident)}
        with self.assertRaisesRegex(ValueError, 'identity mismatch'):
            release.verify_live({}, urls.__getitem__, row)
        wrong = {**live['junavahti_files'], release.DATA[0]: '0' * 64}
        with self.assertRaisesRegex(ValueError, 'identity mismatch'):
            release.verify_live({'junavahti_files': wrong}, urls.__getitem__, row)
        for url in urls:
            with self.subTest(url=url), self.assertRaisesRegex(ValueError, 'differs from release'):
                release.verify_live(live, {**urls, url: b'wrong'}.__getitem__, row)
        self.assertIsNone(release.published(self.state))
        new = fixture()
        for train in new:
            train['departureDate'] = '2026-12-09'
        tomorrow = j.refresh(self.state, NOW + timedelta(days=1), Mock(side_effect=[new, STATIONS]))
        release.verify_live(live, urls.__getitem__, row)
        release.confirm(self.state, live)
        self.assertEqual(release.published(self.state), ident)
        self.assertNotEqual(release.snapshot_digest(self.state), ident)
        with patch.object(j, 'yesterday', return_value='2026-12-09'):
            self.assertTrue(release.due(self.config, self.store, tomorrow))

    def test_confirmed_article_also_satisfies_the_daily_release(self):
        data = self.bundle()
        live = self.artifact(data)
        urls = {j.ORIGIN + (j.PATH if path == release.PAGE else '/' + path): raw
                for path, raw in data.items()}
        release.verify_live(live, urls.__getitem__)
        release.confirm(self.state, live)
        read = Mock(side_effect=AssertionError('unchanged product re-fetched'))
        release.verify_live(live, read, confirmed=release.published(self.state))
        read.assert_not_called()
        self.assertNotIn('live_junavahti_sha256', live)
        with patch.object(j, 'yesterday', return_value=DAY):
            self.assertFalse(release.due(self.config, self.store, self.today))
        self.store.db.execute.assert_not_called()
        data.pop(release.PAGE)
        with self.assertRaisesRegex(ValueError, 'Incomplete Junavahti'):
            self.artifact(data)
