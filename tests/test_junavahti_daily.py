"""Use the existing synthetic reviewed anchor. No remote, indexing or model calls."""
import json
import unittest
from contextlib import nullcontext
from datetime import timedelta
from unittest.mock import Mock, patch

from news_mvp import junavahti as j, junavahti_release as release, live, publish
from news_mvp.release_contract import deployment_record
from test_junavahti import DAY, NOW, STATIONS, fixture
import test_site_refresh as base


class DailySiteRefresh(unittest.TestCase):
    setUp = base.SiteRefreshTests.setUp
    shell = base.SiteRefreshTests.shell

    def test_same_commit_and_anchor_ship_new_day_once_and_resume_original_bytes(self):
        state = self.case.state
        calls = []

        def attempt(remote, runs):
            with patch.object(publish, 'guard'), patch.object(publish, 'cmd', side_effect=self.shell(calls)), \
                    patch.object(publish, 'api', return_value={'object': {'sha': remote}}), \
                    patch.object(publish, 'make_commit', return_value=remote), \
                    patch.object(publish, 'matching_runs', return_value=runs), \
                    patch.object(publish, 'submit_changed_guides'):
                return publish.site_refresh(self.case.config, self.case.cfg)

        def finish(remote, run_id):
            receipt = json.loads((state / 'release.json').read_text())
            deployed = {'id': 'offline', 'url': 'https://example.invalid/', 'environment': 'production',
                        'latest_stage': {'status': 'success'},
                        'deployment_trigger': {'metadata': {'commit_hash': remote}}}
            live_record = deployment_record(receipt, deployed, remote)
            path = state / 'site-refresh-deployments' / str(run_id) / 'live-deployment.json'
            path.parent.mkdir(parents=True)
            path.write_text(json.dumps(live_record))
            run = {'databaseId': run_id, 'headSha': remote, 'status': 'completed', 'conclusion': 'success'}

            def read(url):
                name = url.removeprefix(j.ORIGIN + '/')
                if url.endswith('/'):
                    name += 'index.html'
                return (state / 'live-site' / name).read_bytes()

            with patch.object(publish, '_read_live', side_effect=read), \
                    patch.object(release, 'snapshot_digest', side_effect=AssertionError('mutable day read')):
                self.assertEqual(attempt(remote, [run])['status'], 'deployed')
            self.assertEqual(release.published(state), release.product_digest(live_record['junavahti_files']))

        with patch('urllib.request.urlopen', side_effect=AssertionError('unexpected network')):
            j.refresh(state, NOW, Mock(side_effect=[fixture(), STATIONS]))
            first = attempt(base.REMOTE, [])
            self.assertEqual(first['status'], 'dispatched')
            self.assertEqual(attempt(base.REMOTE, [])['status'], 'awaiting_dispatch_visibility')
            # A fresh local download while waiting must not change the first readback.
            second = fixture()
            for train in second:
                train['departureDate'] = '2026-12-09'
            j.refresh(state, NOW + timedelta(days=1), Mock(side_effect=[second, STATIONS]))
            finish(base.REMOTE, 101)
            self.assertNotEqual(release.published(state), release.snapshot_digest(state))
            remote = 'd' * 40
            next_day = attempt(remote, [])
            self.assertNotEqual(next_day['site_refresh_id'], first['site_refresh_id'])
            self.assertEqual(next_day['status'], 'dispatched')
            finish(remote, 102)
            j.refresh(state, NOW + timedelta(days=1, hours=1), Mock(side_effect=[second, STATIONS]))
            self.assertEqual(attempt(remote, [])['status'], 'idle')
        self.assertEqual(sum(call[:3] == ('gh', 'workflow', 'run') for call in calls), 2)


class DailyScheduler(unittest.TestCase):
    def test_existing_queue_owns_tick_and_complete_day_precedes_discovery(self):
        store = Mock()
        store.db.execute.return_value = []
        store.get.return_value = {'id': 'pending'}
        config = {'enabled': True, 'backend': 'hermes', 'state_dir': 'unused', 'max_attempts': 3,
                  'discovery': {'family': 'news-reviewed-v2'}, 'frontpage_snapshots': True,
                  'authorization_mode': 'steady_state', 'max_new_per_day': 1}
        with patch.object(live, 'load_config', return_value=config), \
                patch.object(live, 'single_tick', return_value=nullcontext(True)), \
                patch.object(live, 'guard'), patch.object(live, 'ensure_table'), \
                patch.object(live, 'database', return_value=nullcontext(store)), \
                patch('news_mvp.frontpage.refresh'), patch.object(j, 'refresh', return_value={'date': DAY}), \
                patch.object(live, 'unresolved_site_refreshes', return_value=[]), \
                patch('news_mvp.backfill.pending', return_value=[{'job_id': 'pending'}]) as pending, \
                patch.object(live, 'publish', return_value={'status': 'deploying'}), \
                patch.object(release, 'due', return_value=True) as due, \
                patch.object(publish, 'site_refresh', return_value={'status': 'dispatched'}) as refresh, \
                patch.object(live, 'discover', side_effect=AssertionError('unexpected discovery')), \
                patch.object(live, '_advance_job', return_value={'status': 'retrying'}):
            self.assertEqual(live._live_tick('unused')['status'], 'deploying')
            pending.return_value = []
            store.db.execute.return_value = [{'id': 'retry', 'packet': '{}', 'error': None}]
            self.assertEqual(live._live_tick('unused')['status'], 'retrying')
            due.assert_not_called()
            refresh.assert_not_called()
            store.db.execute.return_value = []
            self.assertEqual(live._live_tick('unused')['status'], 'junavahti_refresh')
            refresh.assert_called_once_with(config, 'unused')
            store.db.execute.return_value = [{'id': 'art', 'packet': '{}', 'error': 'Image pending'}]
            self.assertEqual(live._live_tick('unused')['status'], 'junavahti_refresh')
            self.assertEqual(refresh.call_count, 2)
