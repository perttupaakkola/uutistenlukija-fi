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
# Warnings as released at 11:58, 12:52 (FMI added one for the north) and 13:59 UTC.
NEW_WARNING = json.loads((Path(__file__).parent / 'fixtures/current_facts/new_warning_20261223.json').read_text())
# Warnings as released 23 Dec 15:19, 16:07, 17:53, 18:21, 21:04 and 22:09 UTC. FMI moved the start of
# the North Karelia warning in force at 15:54 and 18:16; at 22:01 it shortened another one.
RESTAMPED = json.loads((Path(__file__).parent / 'fixtures/current_facts/restamped_20261223.json').read_text())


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

    def test_same_warnings_reissued_under_new_ids_do_not_redeploy(self):
        row = RELEASES[3]
        self.assertNotEqual(row['warnings']['regions'], self.first['warnings']['regions'])
        self.assertEqual(current_facts.changed(snapshot(row), self.published, self.now + timedelta(minutes=1)), '')

    def test_a_real_warning_change_redeploys_at_once(self):
        before, after, later = ({'warnings': row, 'roads': self.first['roads']} for row in NEW_WARNING)
        published = release(self.work.name, snapshot(before), fetched(before))
        self.assertEqual(current_facts.changed(snapshot(after), published, fetched(after)), 'warnings')
        published = release(self.work.name, snapshot(after), fetched(after))
        self.assertEqual(current_facts.changed(snapshot(later), published, fetched(later)), '')
        # Withdrawn before its end: pages would go on showing it.
        gone = snapshot(after, regions={code: [] for code in after['warnings']['regions']})
        self.assertEqual(current_facts.changed(gone, published, fetched(after) + timedelta(minutes=1)), 'warnings')
        # A prolonged warning may keep its title, but the reader sees another end time.
        regions = json.loads(json.dumps(after['warnings']['regions']))
        next(rows for rows in regions.values() if rows)[0]['valid_until'] = '2026-12-31T00:00:00+00:00'
        self.assertEqual(current_facts.changed(snapshot(after, regions=regions), published, fetched(after)), 'warnings')

    def test_a_new_start_for_a_warning_in_force_does_not_redeploy(self):
        rows = [{'warnings': row, 'roads': self.first['roads']} for row in RESTAMPED]
        for before, after in (rows[0:2], rows[2:4]):
            self.assertNotEqual(before['warnings']['regions'], after['warnings']['regions'])
            published = release(self.work.name, snapshot(before), fetched(before))
            self.assertEqual(current_facts.changed(snapshot(after), published, fetched(after)), '')
        published = release(self.work.name, snapshot(rows[4]), fetched(rows[4]))
        self.assertEqual(current_facts.changed(snapshot(rows[5]), published, fetched(rows[5])), 'warnings')

    def test_area_level_and_coming_start_still_redeploy(self):
        row = {'warnings': RESTAMPED[1], 'roads': self.first['roads']}
        now = fetched(row)
        published = release(self.work.name, snapshot(row), now)
        code = next(c for c, items in RESTAMPED[1]['regions'].items()
                    if any('Pohjois-Karjala' in item['title'] for item in items))

        def edited(match, **values):
            regions = json.loads(json.dumps(RESTAMPED[1]['regions']))
            item = next(item for item in regions[code] if match(item))
            item.update({key: value(item[key]) for key, value in values.items()})
            return current_facts.changed(snapshot(row, regions=regions), published, now)

        def current(item):
            return 'Pohjois-Karjala' in item['title']

        def ahead(item):
            return datetime.fromisoformat(item['valid_from']) > now
        self.assertEqual(edited(current, title=lambda text: text), '')
        self.assertEqual(edited(current, title=lambda text: text.replace('Keltainen', 'Oranssi')), 'warnings')
        self.assertEqual(edited(current, title=lambda text: text.replace('Pohjois-Karjala', 'Kainuu')), 'warnings')
        self.assertEqual(edited(ahead, valid_from=lambda at: (
            datetime.fromisoformat(at) + timedelta(hours=1)).isoformat()), 'warnings')

    def test_an_expired_warning_does_not_redeploy(self):
        row = {'warnings': NEW_WARNING[2], 'roads': self.first['roads']}
        ends = datetime.fromisoformat('2026-12-24T13:00:00+00:00')
        released = {**row, 'warnings': {**row['warnings'], 'fetched_at': (ends - timedelta(minutes=10)).isoformat()}}
        published = release(self.work.name, snapshot(released), fetched(released))
        now = ends + timedelta(minutes=5)
        regions = {code: [item for item in rows if datetime.fromisoformat(item['valid_until']) > now]
                   for code, rows in row['warnings']['regions'].items()}
        self.assertNotEqual(regions, row['warnings']['regions'])
        self.assertTrue(any(regions.values()))
        self.assertEqual(current_facts.changed(snapshot(row, regions=regions, fetched_at=now.isoformat()), published, now), '')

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
            self.assertEqual(current_facts.changed(snapshot(self.first, fetched_at=now.isoformat()), self.published, now),
                             'check time' if expected else '')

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
        with patch.object(current_facts, 'due', return_value='warnings'), \
                patch('news_mvp.publish.site_refresh', return_value={'status': 'dispatched'}):
            result = live._finish(Mock(), None, {'state_dir': '/tmp/not-used', 'illustrations': False}, 'config.json', errors)
        self.assertEqual(result['source_errors'], errors)
        self.assertEqual(result['reason'], 'warnings')


if __name__ == '__main__':
    unittest.main()
