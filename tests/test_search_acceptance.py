"""Real catalogue and published listing projection: repeatable Finnish search cases."""
import json
import subprocess
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path

from news_mvp import junavahti, services, site, utility_guides


class SearchAcceptance(unittest.TestCase):
    def test_real_index_query_table(self):
        now = datetime.fromisoformat('2026-12-22T12:00:00+00:00')
        guides = utility_guides.guides(now)
        events = {g['path']: utility_guides.guide_events(g) for g in guides}
        catalogue = services.catalogue(now, guides, events, now.date() - timedelta(days=1))
        rows = json.loads((site.ROOT / 'tests/fixtures/search_real_stories.json').read_text())
        items = [({'created_at': row['published']}, {'title': row['title'], 'summary': row['summary']}, row['path'])
                 for row in rows]
        with tempfile.TemporaryDirectory() as temporary:
            site.render_search_surface(Path(temporary), items, catalogue=catalogue)
            result = subprocess.run(['node', 'tests/test_search_acceptance.cjs', temporary],
                                    cwd=site.ROOT, capture_output=True, text=True, timeout=60)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertIn('47 real-index query expectations', result.stdout)

    def test_departures_require_passenger_station_and_commercial_stop(self):
        day = '2026-12-21'
        stations = [dict(stationShortCode=code, stationName=code, passengerTraffic=passenger, type=kind)
                    for code, passenger, kind in [('YES', True, 'STATION'), ('PASS', True, 'STATION'),
                                                   ('NO', False, 'STATION'), ('SWITCH', True, 'TURNOUT_IN_THE_OPEN_LINE')]]
        trains = [dict(trainType='IC', trainNumber=i, departureDate=day, trainCategory='Long-distance',
                       timeTableRows=[dict(type='DEPARTURE', stationShortCode=code,
                                          trainStopping=code != 'PASS', commercialStop=code != 'PASS',
                                          actualTime=day+'T12:00:00Z', differenceInMinutes=10)
                                      for code in ['YES', 'PASS', 'NO', 'SWITCH']]) for i in range(20)]
        result = junavahti.compute(trains, stations, day)
        rows = result['stations']
        self.assertEqual(rows, [dict(station='YES', departures=20, average_delay_minutes=10)])
        trains[0]['timeTableRows'][0]['commercialStop'] = False
        self.assertEqual(junavahti.compute(trains, stations, day)['stations'], [])

    def test_retained_snapshot_never_presents_unverified_station_departures(self):
        from copy import deepcopy
        from test_junavahti import fixture, STATIONS, DAY
        result = junavahti.compute(fixture(), STATIONS, DAY)
        old = deepcopy(result)
        old.pop('station_method')
        old['stations'] = [dict(station='Palopuro', departures=140, average_delay_minutes=20)]
        body = junavahti.render(old, {}, lambda title, body, *args, **kwargs: body)
        self.assertNotIn('Palopuro', body)
        self.assertIn('Asemakohtaisia pysähdystietoja ei ole vielä saatavilla.', body)
