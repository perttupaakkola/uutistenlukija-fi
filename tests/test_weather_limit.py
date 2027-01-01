"""27 Dec 2026: three yellow notices (31 Dec, 1 Jan, 30 Dec) took three of the five daily stories."""
import json
import sqlite3
import unittest
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

from news_mvp import selection

NOW = datetime(2026, 12, 27, 11, 48, tzinfo=timezone.utc)


def notice(day, level='Moderate', kind='trafficWeather', provider='fmi-warnings'):
    return {'story_key': f'fmi-warning:{day}:{kind}:{level}', 'publication_basis': {'provider': provider},
            'sources': [{'title': 'Liikennesää keskiviikkona: Pohjois-Pohjanmaa', 'text': 'Vaikea ajokeli.'}]}


class WeatherLimit(unittest.TestCase):
    def setUp(self):
        db = sqlite3.connect(':memory:')
        self.addCleanup(db.close)
        db.execute('CREATE TABLE jobs (created_at TEXT, packet TEXT)')
        self.store = SimpleNamespace(db=db)

    def add(self, hours, value):
        self.store.db.execute('INSERT INTO jobs VALUES (?,?)', ((NOW - timedelta(hours=hours)).isoformat(), json.dumps(value)))

    def free(self, value):
        return selection.available_today(self.store, 'weather', value, NOW.timestamp())

    def test_the_second_yellow_notice_of_the_day_waits(self):
        self.add(25, notice('2026-12-28'))
        self.assertTrue(self.free(notice('2026-12-31')))
        self.add(4, notice('2026-12-31'))
        self.assertFalse(self.free(notice('2027-01-01')))
        self.assertFalse(self.free(notice('2026-12-28', kind='wind')))

    def test_severe_warnings_and_other_sources_are_never_limited(self):
        self.add(4, notice('2026-12-31'))
        self.assertTrue(self.free(notice('2026-12-28', 'Severe')))
        self.assertTrue(self.free(notice('2026-12-28', 'Extreme', 'wind')))
        self.assertTrue(self.free(notice('2026-12-28', provider='poliisi-lounais-suomi')))

    def test_a_severe_warning_does_not_use_the_yellow_place(self):
        self.add(2, notice('2026-12-27', 'Severe', 'seaWaveHeight'))
        self.assertTrue(self.free(notice('2026-12-31')))


if __name__ == '__main__':
    unittest.main()
