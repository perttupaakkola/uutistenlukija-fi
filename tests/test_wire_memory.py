"""24 Dec 2026, 17:54 UTC: a slot opened while the clock had ePressi's sports feed to read.

The Border Guard's report on the airspace incident lay in the general feed and was not looked at.
Three of the last five slots had met the sports feed, because a slot comes back 24 hours later and
the four-step feed rota comes back after 24 hours too. Real feeds of that day.
"""
import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from news_mvp import live, official, wire_memory
from news_mvp.discovery import discover
from news_mvp.official_additional import epressi_feed_index
from test_press_wire_major_events import BORDER_GUARD, EPRESSI, FIXTURES, OMA_HAME, SOITE, STT

SPORTS = (FIXTURES / 'epressi_sports_feed_20261224.xml').read_bytes()
SLOT = datetime(2026, 12, 24, 17, 54, 59, tzinfo=timezone.utc)
SPEC = official.policy()['providers']['epressi']
MUNICIPAL, GENERAL, SPORTS_INDEX = SPEC['indexes']
EMPTY = b'<rss><channel></channel></rss>'


class WireMemoryTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.config = {'discovery': {'max_candidates': 5}, 'state_dir': folder.name}
        self.calls = []
        self.general = EPRESSI

    def response(self, url, hosts):
        self.calls.append(url)
        if url == SPORTS_INDEX:
            return SPORTS
        if url == GENERAL:
            return self.general
        if url == official.policy()['providers']['sttinfo']['index']:
            return STT
        return EMPTY if url == MUNICIPAL else b''

    def search(self, now, excluded=(), index=SPORTS_INDEX):
        """The one ePressi page a searching round opens."""
        self.calls.clear()
        with patch.object(official, 'response', self.response), \
                patch('news_mvp.official_additional.epressi_feed_index', return_value=index):
            official.discover(self.config, now, excluded=set(excluded), errors=[], provider_only='epressi')
        self.assertLessEqual(len(self.calls), SPEC['max_fetches_per_tick'])
        return self.calls[1:]

    def watch(self, now):
        self.calls.clear()
        with patch.object(official, 'response', self.response):
            wire_memory.watch(self.config, now)
        return list(self.calls)

    def test_major_release_is_opened_in_the_round_that_reads_the_sports_feed(self):
        self.assertNotIn(BORDER_GUARD['url'], self.search(SLOT))
        self.watch(SLOT - timedelta(minutes=30))
        self.assertEqual(self.search(SLOT), [BORDER_GUARD['url']])
        self.assertEqual(self.search(SLOT, [BORDER_GUARD['url']]), [SOITE])
        self.assertEqual(self.search(SLOT, ['url:' + BORDER_GUARD['url']], MUNICIPAL), [SOITE])
        self.assertNotIn(self.search(SLOT, [BORDER_GUARD['url'], SOITE]),
                         ([BORDER_GUARD['url']], [SOITE], []))

    def test_release_that_left_the_short_feed_is_still_opened(self):
        self.watch(SLOT - timedelta(hours=5))
        self.general = EMPTY
        self.watch(SLOT - timedelta(minutes=30))
        self.assertEqual(self.search(SLOT, index=GENERAL), [BORDER_GUARD['url']])

    def test_searching_round_remembers_what_it_read(self):
        self.search(SLOT - timedelta(hours=1), index=GENERAL)
        self.assertEqual(self.search(SLOT), [BORDER_GUARD['url']])

    def test_memory_ends_at_the_48_hour_limit(self):
        self.watch(SLOT)
        self.general = EMPTY
        later = SLOT + timedelta(hours=47)
        self.assertNotIn(BORDER_GUARD['url'], self.search(later))
        self.watch(later)
        items = json.loads((Path(self.config['state_dir']) / wire_memory.FILE).read_text())['items']
        self.assertEqual(items, {})

    def test_watch_reads_both_general_feeds_at_most_every_half_hour(self):
        self.assertEqual(self.watch(SLOT)[:2], [official.policy()['providers']['sttinfo']['index'], GENERAL])
        self.assertEqual(self.watch(SLOT + timedelta(minutes=15)), [])
        self.assertEqual(self.watch(SLOT + timedelta(minutes=30)).count(GENERAL), 1)
        items = json.loads((Path(self.config['state_dir']) / wire_memory.FILE).read_text())['items']
        self.assertEqual(set(items), {OMA_HAME, BORDER_GUARD['url'], SOITE})

    def test_round_with_a_full_cap_watches_and_admits_nothing(self):
        config = dict(self.config, discovery={'family': 'news-reviewed-v2', 'max_candidates': 5})
        with patch.object(official, 'response', self.response):
            self.assertEqual(discover(config, SLOT, watch_only=True), [])
        self.assertEqual(self.search(SLOT), [BORDER_GUARD['url']])

    def test_live_round_watches_when_the_cap_is_full(self):
        """The real scheduler entry: five stories today, so it may not search."""
        config = {'state_dir': self.config['state_dir'], 'enabled': True, 'backend': 'hermes',
                  'max_attempts': 3, 'max_new_per_day': 5, 'max_source_age_hours': 48,
                  'discovery': {'family': 'news-reviewed-v2', 'max_candidates': 5}}
        with patch.object(live, 'load_config', return_value=config), patch.object(live, 'guard'), \
                patch.object(live.selection, 'available', return_value=False), \
                patch.object(live.editions, 'check'), \
                patch.object(live, 'discover', return_value=[]) as asked, \
                patch.object(live, '_finish', return_value={'status': 'idle'}):
            self.assertEqual(live._live_tick('config.json'), {'status': 'idle'})
        asked.assert_called_once_with(config, watch_only=True)

    def test_unreachable_or_broken_feed_never_stops_the_round(self):
        for failure in (OSError('down'), ValueError('no')):
            with patch.object(official, 'response', side_effect=failure):
                wire_memory.watch(self.config, SLOT)
            (Path(self.config['state_dir']) / wire_memory.FILE).write_text('{broken')
        self.general = b'<html>'
        self.watch(SLOT)
        self.assertEqual(wire_memory.recall(self.config['state_dir'], 'epressi', SPEC, SLOT), [])

    def test_a_slot_at_the_same_time_every_day_meets_every_feed(self):
        days = [SLOT + timedelta(days=i) for i in range(4)]
        self.assertEqual({epressi_feed_index(SPEC, now) for now in days}, set(SPEC['indexes']))
        self.assertEqual({p for now in days[:2] for p in official.active_police_providers(now)},
                         set(official.POLICE_PROVIDERS))
        for size in range(2, 51):
            with self.subTest(size=size):
                self.assertEqual({wire_memory.turn(SLOT + timedelta(days=i), size) for i in range(size)},
                                 set(range(size)))


if __name__ == '__main__':
    unittest.main()
