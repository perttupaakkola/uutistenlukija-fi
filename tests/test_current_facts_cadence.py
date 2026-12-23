"""23 Dec 2026: the warning check time alone redeployed the whole site on nearly every tick."""
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from news_mvp import current_facts, frontpage

# Warnings, roads and day exactly as released at 08:28, 08:53, 09:30 and 10:05 UTC.
RELEASES = json.loads((Path(__file__).parent / 'fixtures/current_facts/releases_20261223.json').read_text())


def fetched(row):
    return datetime.fromisoformat(row['warnings']['fetched_at'])


def snapshot(row, **warnings):
    return {'warnings': {**row['warnings'], **warnings}, 'traffic': row['roads']}


def release(state, snap, now):
    """Read back and confirm a release through the production functions."""
    text = current_facts.content(snap, now)
    live = {'current_facts_sha256': current_facts.hashlib.sha256(text.encode()).hexdigest(), 'remote_commit': 'a' * 40}
    current_facts.verify_live(live, lambda url: (text if url.endswith(current_facts.FILE)
                                                 else frontpage.header_data(snap)).encode())
    current_facts.confirm(state, live)
    return current_facts._published(state)


class RefreshCadence(unittest.TestCase):
    def setUp(self):
        self.work = tempfile.TemporaryDirectory()
        self.addCleanup(self.work.cleanup)
        self.first = RELEASES[0]
        self.now = fetched(self.first)
        self.published = release(self.work.name, snapshot(self.first), self.now)

    def test_real_consecutive_checks_of_the_same_warnings_do_not_redeploy(self):
        for row in RELEASES[1:3]:
            self.assertEqual(row['warnings']['regions'], self.first['warnings']['regions'])
            self.assertNotEqual(row['warnings']['fetched_at'], self.first['warnings']['fetched_at'])
            now = fetched(row)
            self.assertNotEqual(current_facts.content(snapshot(row), now), current_facts.content(snapshot(self.first), self.now))
            self.assertFalse(current_facts.changed(snapshot(row), self.published, now))

    def test_a_real_warning_change_redeploys_at_once(self):
        row = RELEASES[3]
        self.assertNotEqual(row['warnings']['regions'], self.first['warnings']['regions'])
        self.assertTrue(current_facts.changed(snapshot(row), self.published, self.now + timedelta(minutes=1)))

    def test_ended_road_and_new_day_redeploy_at_once(self):
        soon = self.now + timedelta(minutes=5)
        ended = snapshot(self.first)
        ended['traffic'] = {**ended['traffic'], 'GUID1': {
            'ended_at': self.now.isoformat(), 'checked_at': self.now.isoformat(), 'basis': 'ended',
            'source': 'https://example.test', 'sha256': '0' * 64}}
        self.assertTrue(current_facts.changed(ended, self.published, soon))
        self.assertTrue(current_facts.changed(snapshot(self.first), self.published, self.now + timedelta(days=1)))

    def test_check_time_is_renewed_before_pages_hide_the_warnings(self):
        renew = current_facts.WARNINGS_RENEW_SECONDS
        # Pages hide them at 7200 s; two 15 min timer gaps and a deploy must fit in between.
        self.assertLessEqual(renew + 2 * 900 + 600, 7200)
        for seconds, expected in ((renew - 60, False), (renew, True)):
            now = self.now + timedelta(seconds=seconds)
            self.assertEqual(current_facts.changed(snapshot(self.first, fetched_at=now.isoformat()), self.published, now), expected)

    def test_feed_outage_cannot_loop(self):
        now = self.now + timedelta(hours=5)
        self.assertEqual(now.astimezone(frontpage.FI).date(), self.now.astimezone(frontpage.FI).date())
        stale = {**snapshot(self.first), 'helsinki': {'updated_at': now.isoformat(), 'hours': [
            {'time': now.isoformat(), 'temperature': -3.0}]}}
        self.assertFalse(current_facts.changed(stale, self.published, now))

    def test_marker_written_before_this_change_renews_once(self):
        old = {'sha256': '0' * 64, 'remote_commit': 'a' * 40}
        self.assertTrue(current_facts.changed(snapshot(self.first), old, self.now))

    def test_refresh_tick_reports_its_source_errors(self):
        from news_mvp import live
        errors = [{'provider': 'nasa-modis', 'stage': 'discovery', 'error': 'URLError: refused'}]
        with patch.object(current_facts, 'due', return_value=True), \
                patch('news_mvp.publish.site_refresh', return_value={'status': 'dispatched'}):
            result = live._finish(Mock(), None, {'state_dir': '/tmp/not-used', 'illustrations': False}, 'config.json', errors)
        self.assertEqual(result['source_errors'], errors)


if __name__ == '__main__':
    unittest.main()
