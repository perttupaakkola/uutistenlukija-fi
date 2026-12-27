"""25 Dec 2026, 19:23 UTC: Cloudflare refused the Oulu police feed three times in a row (429) in the round that
filled the day's free slot, so nothing from Oulu could compete. The refusals are random; retries only help."""
import contextlib
import io
import os
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError

from news_mvp import official, wire_memory
from news_mvp.discovery import discover_mixed

NOW = datetime(2026, 12, 25, 19, 23, tzinfo=timezone.utc)
URL = 'https://poliisi.fi/-/pyhajarvella-alas-ammuttu-ohjus-raivattiin-onnistuneesti'
FEED = ('<rss><channel><item><title>Pyhäjärvellä alas ammuttu ohjus raivattiin onnistuneesti</title><link>' + URL +
        '</link><pubDate>Fri, 25 Dec 2026 16:28:00 GMT</pubDate></item></channel></rss>').encode()
OULU = official.policy()['providers']['poliisi-oulu']['index']


class PoliceFeedCopy(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.state = folder.name
        self.config = {'discovery': {'family': 'news-reviewed-v2', 'max_candidates': 5}, 'state_dir': self.state}
        self.code, self.feed, self.asked = 200, FEED, []

    def fetch(self, url, hosts):
        self.asked.append(url)
        if self.code != 200:
            raise HTTPError(url, self.code, 'refused', {'cf-mitigated': 'challenge'}, io.BytesIO(b''))
        return self.feed, 'application/rss+xml', url

    def discover(self, now=NOW):
        errors, said = [], io.StringIO()
        with patch.object(official, 'fetch', self.fetch), patch('time.sleep'), contextlib.redirect_stderr(said):
            rows = official.discover(self.config, now=now, errors=errors, provider_only='poliisi-oulu')
        return [row['url'] for row in rows], errors, said.getvalue()

    def test_a_refused_feed_is_read_from_the_copy(self):
        self.assertEqual(self.discover(NOW - timedelta(hours=2)), ([URL], [], ''))
        self.code = 429
        urls, errors, said = self.discover()
        self.assertEqual((urls, errors), ([URL], []))
        self.assertIn('our copy from 120 min ago was read: poliisi-oulu', said)

    def test_no_copy_an_old_copy_or_another_fault_is_reported(self):
        self.code = 429
        self.assertEqual(len(self.discover()[1]), 1)
        self.code = 200
        self.discover(NOW - timedelta(hours=13))
        self.code = 429
        self.assertEqual(len(self.discover()[1]), 1)
        self.code = 200
        self.discover(NOW - timedelta(hours=1))
        self.code = 500
        self.assertEqual(len(self.discover()[1]), 1)

    def test_an_empty_or_broken_answer_does_not_replace_the_copy(self):
        self.discover(NOW - timedelta(hours=1))
        for bad in (b'<rss><channel></channel></rss>', b'<html><p>Just a moment'):
            self.feed = bad
            with contextlib.suppress(ValueError):
                self.discover(NOW - timedelta(minutes=30))
        self.code = 429
        self.assertEqual(self.discover()[0], [URL])

    def test_quiet_rounds_keep_a_copy_of_every_feed(self):
        with patch.object(official, 'fetch', self.fetch), patch('time.sleep'):
            for i in range(6):  # eleven feeds, two a round
                self.asked.clear()
                wire_memory.watch(self.config, NOW - timedelta(minutes=30 * (6 - i)))
                self.assertEqual(sum('poliisi.fi' in url for url in self.asked), 2)
        self.assertEqual({path.stem for path in (Path(self.state) / 'police-feeds').iterdir()},
                         set(official.POLICE_PROVIDERS))
        self.code = 429
        self.assertEqual(self.discover()[0], [URL])

    def test_the_real_round_uses_the_copy_and_counts_the_source_as_healthy(self):
        self.discover(NOW - timedelta(hours=2))
        self.code = 429
        errors = []
        with patch.object(official, 'fetch', self.fetch), patch('news_mvp.discovery.fetch', self.fetch), \
                patch('news_mvp.data_sources.discover_family', return_value=[]), patch('time.sleep'), \
                patch.object(official, 'active_police_providers', return_value={'poliisi-oulu'}), \
                contextlib.redirect_stderr(io.StringIO()):
            rows = discover_mixed(self.config, NOW, errors=errors)
        self.assertIn(URL, [row['url'] for row in rows])
        self.assertNotIn('poliisi-oulu', {error['provider'] for error in errors})

    def test_every_police_department_is_read(self):
        """26 Dec 2026: five of the eleven were missing; their shootings and fatal fires were never seen."""
        self.assertEqual(len(official.POLICE_PROVIDERS), 11)
        addresses = {official.policy()['providers'][p]['index'] for p in official.POLICE_PROVIDERS}
        self.assertEqual(len(addresses), 11)
        asked = set()
        for quarter in range(4):
            turn = official.active_police_providers(NOW + timedelta(minutes=15 * quarter))
            self.assertEqual(len(turn), official.POLICE_FEEDS_PER_TICK)
            asked |= turn
        self.assertEqual(asked, set(official.POLICE_PROVIDERS))

    def test_lost_rounds_never_cost_a_feed_its_turn(self):
        """27 Dec 2026: these were the real rounds after a place opened at 18:08 UTC. Two of the group's turns
        fell between rounds or in one that only finished a page refresh; the Nakkila crash was not read."""
        rounds = [datetime(2026, 12, 27, 18, m, tzinfo=timezone.utc) for m in (27, 44)] + [
            datetime(2026, 12, 27, 19, m, tzinfo=timezone.utc) for m in (0, 34)]
        by_clock = set().union(*(official.active_police_providers(now) for now in rounds))
        self.assertNotIn('poliisi-lounais-suomi', by_clock)
        read = []
        with patch.object(official, 'fetch', self.fetch), patch('time.sleep'):
            for now in rounds:
                group = official.active_police_providers(now, self.state)
                self.assertEqual(len(group), official.POLICE_FEEDS_PER_TICK)
                self.assertFalse(group & set(read[-3:]))
                for name in group:
                    official.police_feed(name, official.policy()['providers'][name], self.state, now)
                read += group
        self.assertEqual(set(read), set(official.POLICE_PROVIDERS))
        (Path(self.state) / 'police-asked.json').write_text('{broken')
        self.assertEqual(len(official.active_police_providers(NOW, self.state)), official.POLICE_FEEDS_PER_TICK)

    def test_a_refused_feed_also_loses_its_place_in_the_queue(self):
        self.code = 429
        self.discover()
        self.assertNotIn('poliisi-oulu', official.active_police_providers(NOW + timedelta(minutes=15), self.state))

    def test_a_serious_event_waits_in_the_copy_until_the_slot_is_free(self):
        def item(slug, title, hours):
            return (f'<item><title>{title}</title><link>https://poliisi.fi/-/{slug}</link>'
                    f'<pubDate>{format_datetime(NOW - timedelta(hours=hours))}</pubDate></item>')
        feed = ('<rss><channel>' + item('neuvonta', 'Poliisin neuvonta palvelee loppiaisena', 1)
                + item('koulu', 'Koulukiertue sai kiitosta', 2) + item('lupa', 'Lupa-asioita Parikkalassa', 3)
                + item('ampuminen', 'Jatkotiedote Kouvolan ampumistapaukseen', 4)
                + item('vanha', 'Puukotus Imatralla', 60) + '</channel></rss>').encode()
        name = 'poliisi-kaakkois-suomi'
        copy = Path(self.state) / 'police-feeds' / (name + '.xml')
        copy.parent.mkdir(parents=True, exist_ok=True)
        copy.write_bytes(feed)
        event = 'https://poliisi.fi/-/ampuminen'
        for age, excluded, expected in ((1, (), [event]), (5, (), [event]), (7, (), []), (1, (event,), [])):
            os.utime(copy, ((NOW - timedelta(hours=age)).timestamp(),) * 2)
            rows = official.police_waiting(name, self.state, NOW, excluded)
            self.assertEqual([row['url'] for row in rows], expected, (age, excluded))
        self.assertEqual(official.police_waiting(name, None, NOW, ()), [])
        with patch.object(official, 'response', return_value=feed):
            rows = official.discover(self.config, now=NOW, provider_only=name)
        self.assertEqual((rows[0]['url'], len(rows)), (event, 3))


if __name__ == '__main__':
    unittest.main()
