import json
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import Mock

from news_mvp import junavahti as j

FIXTURE = Path(__file__).parent / 'fixtures/junavahti_overnight_pyo269_20261215.json'


class OvernightTrainWait(unittest.TestCase):
    """Real Digitraffic record: night train PYO269 left Helsinki 15 Dec and was
    due at Kolari 10:55 Helsinki time on 16 Dec. At 06:09 the 15 Dec day was
    correctly still open; the monitor alarmed only because it expected the day
    by 06:00. The refresh now records the reason so waiting is distinguishable."""

    def setUp(self):
        self.train = json.loads(FIXTURE.read_text(encoding='utf-8'))

    def test_overnight_train_keeps_day_open_and_reason_is_recorded(self):
        now = datetime(2026, 12, 16, 4, 9, tzinfo=timezone.utc)
        with tempfile.TemporaryDirectory() as state:
            with self.assertLogs(j.LOG, level='WARNING') as logs:
                self.assertIsNone(j.refresh(state, now, Mock(return_value=[self.train])))
            self.assertIn('Train still running', logs.output[0])
            attempts = json.loads((Path(state) / 'junavahti/attempts.json').read_text())
            self.assertEqual(attempts['date'], '2026-12-15')
            self.assertEqual(attempts['count'], 1)
            self.assertEqual(attempts['error'], 'ValueError: Train still running')

    def test_day_closes_after_the_night_train_arrives(self):
        arrived = json.loads(json.dumps(self.train))
        arrived['runningCurrently'] = False
        arrived['timeTableRows'][-1]['actualTime'] = '2026-12-16T08:57:00.000Z'
        arrived['timeTableRows'][-1]['differenceInMinutes'] = 2
        commuter = {'trainNumber': 1, 'trainType': 'HL', 'departureDate': '2026-12-15',
                    'trainCategory': 'Commuter', 'cancelled': False, 'timeTableRows': [
                        {'stationShortCode': 'HKI', 'type': 'DEPARTURE',
                         'actualTime': '2026-12-15T09:00:00Z', 'differenceInMinutes': 0},
                        {'stationShortCode': 'KLI', 'type': 'ARRIVAL',
                         'scheduledTime': '2026-12-15T10:00:00Z',
                         'actualTime': '2026-12-15T10:00:00Z', 'differenceInMinutes': 0}]}
        stations = [{'stationShortCode': 'HKI', 'stationName': 'Helsinki asema'},
                    {'stationShortCode': 'KLI', 'stationName': 'Kolari asema'}]
        now = datetime(2026, 12, 16, 9, 10, tzinfo=timezone.utc)
        with tempfile.TemporaryDirectory() as state:
            result = j.refresh(state, now, Mock(side_effect=[[arrived, commuter], stations]))
        self.assertEqual(result['date'], '2026-12-15')
        self.assertEqual(result['totals']['Long-distance']['arrivals'], 1)


if __name__ == '__main__':
    unittest.main()
