import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch
from urllib.error import HTTPError, URLError

from news_mvp import source_outage
from news_mvp.discovery import discover_mixed

T0 = datetime(2026, 10, 29, 4, 0, tzinfo=timezone.utc)


class SourceOutage(unittest.TestCase):
    """NASA MODIS, 29 Oct - 22 Dec 2026: refused on every tick for 54 days."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.config = {'discovery': {'family': 'news-reviewed-v2', 'max_candidates': 1},
                       'state_dir': tmp.name}
        self.calls = []

    def tick(self, now, failure=None):
        def nasa(*args, **kwargs):
            self.calls.append(now)
            if failure:
                raise failure
            return [{'family': 'nasa-modis', 'url': 'https://example.test/nasa'}]
        errors = []
        with patch('news_mvp.official.discover', return_value=[]), \
                patch('news_mvp.discovery.discover', side_effect=nasa), \
                patch('news_mvp.data_sources.discover_family', return_value=[]):
            rows = discover_mixed(self.config, now, errors=errors)
        return rows, [e for e in errors if e['provider'] == 'nasa-modis']

    def refused(self):
        return URLError(ConnectionRefusedError(111, 'Connection refused'))

    def test_dead_server_is_asked_every_tick_for_a_day_then_every_six_hours(self):
        for i in range(4 * 24 * 3):  # three days of 15-minute ticks
            self.tick(T0 + timedelta(minutes=15 * i), self.refused())
        day = timedelta(hours=24)
        self.assertEqual(len([c for c in self.calls if c - T0 < day]), 96)
        later = [c for c in self.calls if c - T0 >= day]
        self.assertLessEqual(len(later), 9)
        self.assertGreaterEqual(len(later), 7)

    def test_paused_source_logs_no_failure_and_recovers_on_its_next_retry(self):
        self.tick(T0, self.refused())
        self.tick(T0 + timedelta(hours=25), self.refused())
        self.assertEqual(self.tick(T0 + timedelta(hours=26), self.refused()), ([], []))
        rows, errors = self.tick(T0 + timedelta(hours=32))
        self.assertEqual((len(rows), errors), (1, []))
        self.assertEqual(source_outage.load(self.config['state_dir']), {})
        self.assertEqual(len(self.tick(T0 + timedelta(hours=32, minutes=15))[0]), 1)

    def test_only_an_unanswering_server_is_paused(self):
        for failure in (ValueError('Unexpected NASA index response'),
                        HTTPError('https://x.test', 403, 'Forbidden', {}, None)):
            self.tick(T0, failure)
            self.assertEqual(len(self.tick(T0 + timedelta(hours=30), failure)[1]), 1)
        self.assertEqual(source_outage.load(self.config['state_dir']), {})
        self.tick(T0, HTTPError('https://x.test', 502, 'Bad Gateway', {}, None))
        self.assertIn('nasa-modis', source_outage.load(self.config['state_dir']))


if __name__ == '__main__':
    unittest.main()
