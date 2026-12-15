import json
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import Mock

from news_mvp import junavahti as j

FIXTURE = Path(__file__).parent / 'fixtures/junavahti_stuck_running_20261214.json'
STATIONS = [{'stationShortCode': 'JY', 'stationName': 'Jyv\u00e4skyl\u00e4 asema'},
            {'stationShortCode': 'TMU', 'stationName': 'Tampere Moreeni'}]


class StuckRunningFlag(unittest.TestCase):
    """Real Digitraffic record: MV10411 kept runningCurrently=true with no
    terminal arrival, blocking every hourly refresh of 14 Dec 2026."""

    def setUp(self):
        self.train = json.loads(FIXTURE.read_text(encoding='utf-8'))
        self.assertTrue(self.train['runningCurrently'])
        self.assertIsNone(self.train['timeTableRows'][-1].get('actualTime'))

    def test_recent_running_train_still_blocks_the_day(self):
        now = datetime(2026, 12, 14, 13, 0, tzinfo=timezone.utc)
        with self.assertRaisesRegex(ValueError, 'still running'):
            j._validate_day([self.train], '2026-12-14', now)

    def test_stale_running_flag_becomes_a_counted_gap(self):
        now = datetime(2026, 12, 15, 12, 57, tzinfo=timezone.utc)
        j._validate_day([self.train], '2026-12-14', now)
        others = [normal(1, 'Long-distance', 'IC'), normal(2, 'Commuter', 'HL')]
        with tempfile.TemporaryDirectory() as state:
            result = j.refresh(state, now, Mock(side_effect=[[self.train] + others, STATIONS]))
        self.assertEqual(result['date'], '2026-12-14')
        totals = result['totals']['Long-distance']
        self.assertEqual((totals['trains'], totals['arrivals'], totals['missing_arrivals']), (2, 1, 1))
        stuck = [row for row in result['trains'] if row['train'] == 'MV10411']
        self.assertIsNone(stuck[0]['arrival_delay_minutes'])


def normal(number, category, kind):
    return {'trainNumber': number, 'trainType': kind, 'departureDate': '2026-12-14',
            'trainCategory': category, 'cancelled': False, 'timeTableRows': [
                {'stationShortCode': 'JY', 'type': 'DEPARTURE',
                 'actualTime': '2026-12-14T09:00:00Z', 'differenceInMinutes': 1},
                {'stationShortCode': 'TMU', 'type': 'ARRIVAL', 'scheduledTime': '2026-12-14T10:00:00Z',
                 'actualTime': '2026-12-14T10:02:00Z', 'differenceInMinutes': 2}]}


if __name__ == '__main__':
    unittest.main()
