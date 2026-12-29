"""29 Dec 2026: one look at the live site 8 seconds after a deploy met Cloudflare's changeover and undid a good release."""
import hashlib
import json
import unittest
from unittest.mock import Mock, patch

from news_mvp import current_facts, frontpage, junavahti as j, publish
from news_mvp.release_contract import deployment_record
from test_junavahti import NOW, STATIONS, fixture
import test_site_refresh as base


class Clock:
    def __init__(self):
        self.now = 1000.0

    def monotonic(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds


class ReadbackSettles(unittest.TestCase):
    def setUp(self):
        self.clock = Clock()
        patcher = patch.object(publish, 'time', Mock(wraps=publish.time, monotonic=self.clock.monotonic,
                                                     sleep=self.clock.sleep))
        patcher.start()
        self.addCleanup(patcher.stop)

    def facts(self, settles_at, stale):
        """The two real files of 29 Dec: 'current facts' was old at 19:31:18, the header at 19:31:26."""
        header = json.dumps({'warnings': None}).encode()
        facts = json.dumps({'header_sha256': hashlib.sha256(header).hexdigest()}).encode()
        live = {'current_facts_sha256': hashlib.sha256(facts).hexdigest()}

        def read(url):
            new = facts if url.endswith(current_facts.FILE) else header
            return b'{}' if stale in url and self.clock.now < 1000 + settles_at else new
        with patch.object(current_facts, 'shown', return_value={}):
            publish._settled(lambda: current_facts.verify_live(live, read))
        return live

    def test_the_longest_changeover_on_record_passes_in_one_round(self):
        for stale in (current_facts.FILE, frontpage.HEADER_FILE):
            with self.subTest(stale=stale):
                self.clock.now = 1000.0
                self.assertIn('live_current_facts_sha256', self.facts(65, stale))
                self.assertLess(self.clock.now, 1000 + 80)

    def test_a_lasting_mismatch_is_still_refused_within_two_minutes(self):
        with self.assertRaisesRegex(ValueError, 'Live warning/header asset differs'):
            self.facts(9999, frontpage.HEADER_FILE)
        self.assertLessEqual(self.clock.now, 1000 + publish.SETTLE_SECONDS)

    def test_other_faults_are_reported_at_once(self):
        for error in (ValueError('Invalid live current facts digest'), ValueError('Public article differs from reviewed '
                      'content/licence'), KeyError('x'), OSError('down')):
            with self.subTest(error=error), self.assertRaises(type(error)):
                publish._settled(Mock(side_effect=error))
            self.assertEqual(self.clock.now, 1000.0)


class SiteRefreshDuringChangeover(unittest.TestCase):
    shell = base.SiteRefreshTests.shell

    def setUp(self):
        base.SiteRefreshTests.setUp(self)
        ReadbackSettles.setUp(self)

    def test_a_refresh_waits_for_the_new_stylesheet_and_deploys(self):
        state, remote, stale = self.case.state, base.REMOTE, []

        def attempt(runs):
            with patch.object(publish, 'guard'), patch.object(publish, 'cmd', side_effect=self.shell([])), \
                    patch.object(publish, 'api', return_value={'object': {'sha': remote}}), \
                    patch.object(publish, 'make_commit', return_value=remote), \
                    patch.object(publish, 'matching_runs', return_value=runs), \
                    patch.object(publish, 'submit_changed_guides'):
                return publish.site_refresh(self.case.config, self.case.cfg)

        def read(url):
            if url.endswith('style.css') and self.clock.now < 1035:  # 25 Dec 2026: 35 seconds
                stale.append(url)
                return b'old stylesheet'
            name = url.removeprefix(j.ORIGIN + '/') + ('index.html' if url.endswith('/') else '')
            return (state / 'live-site' / name).read_bytes()

        with patch('urllib.request.urlopen', side_effect=AssertionError('unexpected network')):
            j.refresh(state, NOW, Mock(side_effect=[fixture(), STATIONS]))
            self.assertEqual(attempt([])['status'], 'dispatched')
            receipt = json.loads((state / 'release.json').read_text())
            deployed = {'id': 'offline', 'url': 'https://example.invalid/', 'environment': 'production',
                        'latest_stage': {'status': 'success'},
                        'deployment_trigger': {'metadata': {'commit_hash': remote}}}
            path = state / 'site-refresh-deployments' / '101' / 'live-deployment.json'
            path.parent.mkdir(parents=True)
            path.write_text(json.dumps(deployment_record(receipt, deployed, remote)))
            run = {'databaseId': 101, 'headSha': remote, 'status': 'completed', 'conclusion': 'success'}
            with patch.object(publish, '_read_live', side_effect=read):
                self.assertEqual(attempt([run])['status'], 'deployed')
        self.assertTrue(stale)


if __name__ == '__main__':
    unittest.main()
