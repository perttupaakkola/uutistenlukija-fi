from style_support import css as stylesheet_css
"""Small, hand-made Digitraffic fixtures; no network access in this suite."""
import ast
import copy
import csv
import gzip
import io
import json
import re
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import Mock, patch

from news_mvp import junavahti as j, site

DAY = '2026-12-08'
NOW = datetime(2026, 12, 9, 10, tzinfo=timezone.utc)
STATIONS = [{'stationShortCode': 'HKI', 'stationName': 'Helsinki asema', 'passengerTraffic': True, 'type': 'STATION'},
            {'stationShortCode': 'PSL', 'stationName': 'Pasila asema', 'passengerTraffic': True, 'type': 'STATION'},
            {'stationShortCode': 'TPE', 'stationName': 'Tampere asema', 'passengerTraffic': True, 'type': 'STATION'}]


def train(number, delay, category='Long-distance', cancelled=False):
    return {'trainNumber': number, 'trainType': 'IC' if category == 'Long-distance' else 'HL',
            'departureDate': DAY, 'trainCategory': category, 'cancelled': cancelled,
            'timeTableRows': [
                {'stationShortCode': 'HKI', 'type': 'DEPARTURE', 'trainStopping': True, 'commercialStop': True,
                 'actualTime': DAY + 'T09:00:00Z', 'differenceInMinutes': 2},
                {'stationShortCode': 'PSL', 'type': 'ARRIVAL',
                 'actualTime': DAY + 'T09:10:00Z', 'differenceInMinutes': 90},
                {'stationShortCode': 'TPE', 'type': 'ARRIVAL',
                 'actualTime': '2026-12-09T01:00:00Z', 'differenceInMinutes': delay}]}


def fixture():
    return [train(1, 4), train(2, 16), train(3, 5, 'Commuter'), train(4, 99, cancelled=True)]


class EmptyStore:
    def articles(self):
        return []

    def mark_rendered(self, ids):
        pass


class Junavahti(unittest.TestCase):
    def setUp(self):
        blocker = patch.object(j, 'urlopen', side_effect=AssertionError('Network forbidden in tests'))
        blocker.start()
        self.addCleanup(blocker.stop)

    def result(self):
        return j.compute(fixture(), STATIONS, DAY)

    def seed(self, state):
        reader = Mock(side_effect=[fixture(), STATIONS])
        result = j.refresh(state, NOW, reader)
        self.assertIsNotNone(result)
        return result

    def test_computation_uses_last_arrival_and_separates_categories_and_cancellations(self):
        trains = fixture()
        original = copy.deepcopy(trains)
        result = j.compute(trains, STATIONS, DAY)
        self.assertEqual(trains, original)
        long = result['totals']['Long-distance']
        commuter = result['totals']['Commuter']
        self.assertEqual((long['trains'], long['arrivals'], long['cancelled']), (2, 2, 1))
        self.assertEqual((long['on_time_pct'], long['within_15_pct']), (50, 50))
        self.assertEqual((commuter['trains'], commuter['on_time_pct'], commuter['within_15_pct']), (1, 0, 100))
        self.assertEqual([row['train'] for row in result['worst_trains']], ['IC2', 'IC1'])
        self.assertEqual(result['trains'][0]['origin'], 'Helsinki')
        self.assertEqual(result['trains'][0]['destination'], 'Tampere')
        self.assertEqual(result['trains'][0]['arrival_delay_minutes'], 4)
        self.assertIsNone(result['trains'][3]['arrival_delay_minutes'])
        self.assertEqual(result['routes'], [])
        self.assertEqual(result['stations'], [])

    def test_boundaries_missing_arrivals_freight_and_departure_day(self):
        trains = [train(1, -3), train(2, 5), train(3, 15), train(4, 16), train(5, 0)]
        for row in trains[-1]['timeTableRows']:
            row.pop('actualTime')
        freight = train(6, 100, 'Cargo')
        other_day = train(7, 100)
        other_day['departureDate'] = '2026-12-07'
        result = j.compute(trains + [freight, other_day], STATIONS, DAY)
        totals = result['totals']['Long-distance']
        self.assertEqual((totals['trains'], totals['arrivals'], totals['missing_arrivals']), (5, 4, 1))
        self.assertEqual(totals['on_time_pct'], 25)
        self.assertEqual(totals['within_15_pct'], 75)
        self.assertIsNone(result['totals']['Commuter']['on_time_pct'])
        self.assertEqual(len(result['trains']), 5)
        # A prior visit to the very same station is not the scheduled terminal.
        one = train(8, 2)
        one['timeTableRows'].append({'type': 'ARRIVAL', 'stationShortCode': 'TPE',
                                     'scheduledTime': '2026-12-09T02:00:00Z', 'differenceInMinutes': 100})
        self.assertIsNone(j.compute([one], STATIONS, DAY)['trains'][0]['arrival_delay_minutes'])
        one['timeTableRows'][-2]['differenceInMinutes'] = None
        self.assertEqual(j.compute([one], STATIONS, DAY)['totals']['Long-distance']['missing_arrivals'], 1)

    def test_route_and_station_minimums_rankings_direction_and_limits(self):
        trains = [train(number, 16 if number < 5 else 0) for number in range(20)]
        for item in trains:
            item['timeTableRows'][0]['differenceInMinutes'] = 10
        reverse = [train(100 + number, 4, 'Commuter') for number in range(5)]
        for item in reverse:
            item['timeTableRows'][0]['stationShortCode'] = 'TPE'
            item['timeTableRows'][-1]['stationShortCode'] = 'HKI'
        result = j.compute(trains + reverse, STATIONS, DAY)
        self.assertEqual(len(result['routes']), 2)
        self.assertEqual(result['routes'][0]['on_time_pct'], 75)
        self.assertEqual(result['routes'][1]['on_time_pct'], 100)
        self.assertEqual(result['routes'][1]['origin'], 'Tampere')
        self.assertEqual(result['stations'], [{'station': 'Helsinki', 'departures': 20, 'average_delay_minutes': 10}])
        many = [train(number, number) for number in range(30)]
        ranked = j.compute(many, STATIONS, DAY)['worst_trains']
        self.assertEqual(len(ranked), 10)
        self.assertEqual(ranked[0]['arrival_delay_minutes'], 29)
        # Nine routes and stations clear their sample floors: retain only the worst eight.
        many = []
        for route in range(9):
            for number in range(20):
                item = train(route * 100 + number, route)
                item['timeTableRows'][0].update(stationShortCode=f'S{route}', differenceInMinutes=route)
                many.append(item)
        result = j.compute(many, STATIONS + [dict(stationShortCode=f'S{n}', stationName=f'S{n}', passengerTraffic=True, type='STATION') for n in range(9)], DAY)
        self.assertEqual(len(result['routes']), 8)
        self.assertEqual(len(result['stations']), 8)
        self.assertEqual(result['stations'][0]['station'], 'S8')
        self.assertEqual(j.compute(trains[:19], STATIONS, DAY)['stations'], [])
        self.assertEqual(j.compute(trains[:4], STATIONS, DAY)['routes'], [])

    def test_december_13_audit_census_and_hl9199_terminal_gap(self):
        # The cohort counts are reconstructed. HL9199 below keeps the three
        # relevant rows and fields from Fintraffic / Digitraffic, CC BY 4.0.
        # https://rata.digitraffic.fi/api/v1/trains/2026-12-13
        day = '2026-12-13'
        trains = [train(n, 4 if n < 155 else 5) for n in range(200)]
        trains += [train(1000 + n, 4 if n < 753 else 15, 'Commuter') for n in range(786)]
        trains += [train(n, 0, 'Commuter', cancelled=True) for n in (9101, 9102)]
        gap = train(9199, 12, 'Commuter')
        gap['timeTableRows'] = [
            dict(type='DEPARTURE', stationShortCode='HKI', cancelled=False,
                 scheduledTime=day+'T11:31:00.000Z', actualTime=day+'T11:41:11.000Z', differenceInMinutes=10),
            dict(type='ARRIVAL', stationShortCode='HKH', cancelled=False,
                 scheduledTime=day+'T11:52:36.000Z', actualTime=day+'T12:04:21.000Z', differenceInMinutes=12),
            dict(type='ARRIVAL', stationShortCode='KE', cancelled=True,
                 scheduledTime=day+'T12:05:00.000Z', differenceInMinutes=12),
        ]
        trains.append(gap)
        for item in trains:
            item['departureDate'] = day
        stations = STATIONS + [{'stationShortCode': 'HKH', 'stationName': 'Hiekkaharju'},
                               {'stationShortCode': 'KE', 'stationName': 'Kerava'}]
        result = j.compute(trains, stations, day)
        commuter = result['totals']['Commuter']
        self.assertEqual((commuter['trains'], commuter['cancelled'], commuter['missing_arrivals']), (787, 2, 1))
        self.assertEqual((commuter['on_time'], commuter['arrivals']), (753, 786))
        self.assertEqual(result['totals']['Long-distance']['on_time_pct'], 77.5)
        self.assertIn('95,8 %', j.summary(result))
        rows = list(csv.DictReader(io.StringIO(j.csv_data(result))))
        self.assertEqual(len(rows), 989)
        self.assertEqual({row['date'] for row in rows}, {day})
        row = next(row for row in rows if row['train'] == 'HL9199')
        self.assertEqual((row['destination'], row['destination_code']), ('Kerava', 'KE'))
        self.assertEqual((row['cancelled'], row['partly_cancelled']), ('False', 'True'))
        for column in ('arrival_station', 'arrival_station_code', 'arrival_delay_minutes',
                       'on_time', 'within_15_minutes'):
            self.assertEqual(row[column], '')

    def test_partial_cancellation_and_route_denominators_share_the_csv_rows(self):
        trains = [train(i, delay) for i, delay in enumerate((4, 5, 15, 16, -1, 1, 1))]
        trains[0]['timeTableRows'][1]['cancelled'] = True
        trains[5]['timeTableRows'][-1]['cancelled'] = True
        trains[6]['cancelled'] = True
        result = j.compute(trains, STATIONS, DAY)
        totals = result['totals']['Long-distance']
        route, = result['routes']
        self.assertEqual({key: route[key] for key in totals}, totals)
        self.assertEqual((route['trains'], route['arrivals'], route['missing_arrivals']), (6, 5, 1))
        self.assertEqual((route['partly_cancelled'], route['cancelled']), (2, 1))
        self.assertEqual((route['on_time'], route['within_15']), (2, 4))
        rows = {row['train']: row for row in csv.DictReader(io.StringIO(j.csv_data(result)))}
        self.assertEqual(rows['IC0']['on_time'], 'True')
        self.assertEqual(rows['IC1']['on_time'], 'False')
        self.assertEqual(rows['IC2']['within_15_minutes'], 'True')
        self.assertEqual(rows['IC5']['partly_cancelled'], 'True')
        self.assertEqual(rows['IC5']['arrival_delay_minutes'], '')
        self.assertEqual(rows['IC6']['partly_cancelled'], 'False')
        self.assertEqual(j.update_history({}, result)[DAY]['routes'], [route])
        trains[4]['timeTableRows'][-1].pop('actualTime')
        few = j.compute(trains, STATIONS, DAY)
        self.assertEqual(few['routes'], [])
        self.assertEqual(few['route_totals'][0]['arrivals'], 4)

    def test_legacy_history_is_labelled_and_not_compared_with_the_new_series(self):
        old = '2026-12-07'
        history = {old: {'Long-distance': {'on_time_pct': 23.1}}}
        current = self.result()
        updated = j.update_history(history, current)
        self.assertEqual(updated[old]['method'], j.LEGACY_METHOD)
        self.assertEqual(updated[DAY]['method'], j.METHOD)
        page = j.render(current, updated, site.page)
        self.assertIn('sarja alkaa 8.12.2026', page)
        self.assertNotIn('23,1 %', page)
        # On an outage during migration, disclose exactly what the old cache measured.
        current.pop('method')
        legacy = j.render(current, j.update_history({}, current), site.page)
        self.assertIn('Havainto voi olla väliasemalta', legacy)
        self.assertNotIn('eilen', legacy.lower())
        self.assertNotIn('saapui määränpäähän', legacy)

    def test_new_day_waits_for_overnight_train_then_uses_its_departure_day(self):
        with tempfile.TemporaryDirectory() as state:
            old = self.seed(state)
            now = datetime.fromisoformat('2026-12-10T00:00:00+02:00')
            trains = fixture()
            for item in trains:
                item['departureDate'] = '2026-12-09'
            stop = trains[0]['timeTableRows'][-1]
            stop.update(scheduledTime='2026-12-10T00:10:00+02:00', actualTime=None,
                        liveEstimateTime='2026-12-10T00:12:00+02:00')
            with self.assertLogs(j.LOG, level='WARNING'):
                self.assertEqual(j.refresh(state, now, Mock(return_value=trains)), old)
            self.assertEqual(j.load(state)[0], old)
            stop.update(actualTime='2026-12-10T00:14:00+02:00')
            new = j.refresh(state, now + timedelta(hours=1), Mock(side_effect=[trains, STATIONS]))
            self.assertEqual(new['date'], '2026-12-09')
            self.assertEqual(new['trains'][0]['arrival_delay_minutes'], 4)
            self.assertIn('9.12.2026', j.summary(new))

    def test_mixed_dates_truncated_responses_and_running_trains_retain_the_good_day(self):
        with tempfile.TemporaryDirectory() as state:
            old = self.seed(state)
            mixed, running, wrong = fixture(), fixture(), fixture()
            mixed[-1]['departureDate'] = '2026-12-07'
            running[-2]['runningCurrently'] = True
            # Recently observed, so the flag is still trusted (stale flags: see
            # test_junavahti_stuck_running).
            running[-2]['timeTableRows'][-1]['actualTime'] = '2026-12-09T15:00:00Z'
            for item in wrong:
                item['departureDate'] = '2026-12-07'
            for hour, bad in enumerate((mixed, running, wrong, fixture()[:2], fixture()[:3],
                                        fixture() + [train(1, 4)]), start=1):
                with self.subTest(hour=hour), self.assertLogs(j.LOG, level='WARNING'):
                    self.assertEqual(j.refresh(state, NOW + timedelta(hours=hour),
                                               Mock(side_effect=[bad, STATIONS])), old)
                    self.assertEqual(j.load(state)[0], old)

    def test_incomplete_day_attempts_are_bounded_and_reset_on_day_change(self):
        with tempfile.TemporaryDirectory() as state, patch.object(j, 'MAX_DAILY_ATTEMPTS', 2):
            reader = Mock(side_effect=OSError('outage'))
            with self.assertLogs(j.LOG, level='WARNING'):
                for hour in (0, 1, 2, 3):
                    self.assertIsNone(j.refresh(state, NOW + timedelta(hours=hour), reader))
                self.assertEqual(reader.call_count, 2)
                self.assertIsNone(j.refresh(state, NOW + timedelta(days=1), reader))
                self.assertEqual(reader.call_count, 3)
            self.assertEqual(j.load(state), (None, {}))

    def test_expired_estimate_is_a_gap_and_later_arrival_replaces_it(self):
        trains = fixture()
        stop = trains[0]['timeTableRows'][-1]
        stop.update(scheduledTime='2026-12-09T01:00:00Z', actualTime=None,
                    liveEstimateTime='2026-12-09T01:15:00Z', differenceInMinutes=15)
        with tempfile.TemporaryDirectory() as state:
            gap = j.refresh(state, NOW, Mock(side_effect=[trains, STATIONS]))
            self.assertEqual(gap['totals']['Long-distance']['missing_arrivals'], 1)
            self.assertIsNone(gap['trains'][0]['arrival_delay_minutes'])
            stop.update(actualTime='2026-12-09T01:04:00Z', differenceInMinutes=4)
            complete = j.refresh(state, NOW + timedelta(hours=1), Mock(side_effect=[trains, STATIONS]))
            self.assertEqual(complete['totals']['Long-distance']['arrivals'], 2)
            self.assertEqual(j.load(state)[1][DAY]['Long-distance']['on_time'], 1)

    def test_helsinki_day_handles_midnight_and_dst(self):
        self.assertEqual(j.yesterday(datetime.fromisoformat('2026-12-08T22:30:00+00:00')), DAY)
        self.assertEqual(j.yesterday(datetime.fromisoformat('2026-07-08T21:30:00+00:00')), '2026-07-08')
        self.assertEqual(j.yesterday(datetime.fromisoformat('2026-03-29T21:30:00+00:00')), '2026-03-29')
        with self.assertRaises(ValueError):
            j.yesterday(datetime(2026, 12, 9))

    def test_history_is_pure_bounded_and_does_not_invent_days(self):
        history = {(NOW.date() - timedelta(days=offset)).isoformat(): {} for offset in range(80)}
        original = copy.deepcopy(history)
        updated = j.update_history(history, self.result())
        self.assertEqual(history, original)
        self.assertEqual(len(updated), 60)
        current = {**self.result()['totals'], 'method': j.METHOD,
                   'routes': self.result()['route_totals'], 'stations': self.result()['stations']}
        self.assertEqual(updated[DAY], current)
        self.assertEqual(j.update_history({}, self.result()), {DAY: current})
        sparse = {'2026-01-01': {}}
        self.assertEqual(j.update_history(sparse, self.result()), {DAY: current})

    def test_fetch_decodes_gzip_and_retries_once_with_required_headers(self):
        def response(raw):
            result = io.BytesIO(raw)
            result.headers = {'Content-Encoding': 'gzip'}
            return result
        url = j.API + '/trains/' + DAY
        with patch.object(j, 'urlopen', side_effect=[OSError('offline'), response(gzip.compress(b'[]'))]) as opener:
            self.assertEqual(j.fetch_json(url), [])
            self.assertEqual(opener.call_count, 2)
            request = opener.call_args.args[0]
            self.assertEqual(request.get_header('Accept-encoding'), 'gzip')
            self.assertEqual(request.get_header('Digitraffic-user'), 'uutistenlukija.fi')
            self.assertEqual(opener.call_args.kwargs['timeout'], 60)
        with patch.object(j, 'urlopen', side_effect=OSError('offline')) as opener:
            with self.assertRaises(OSError):
                j.fetch_json(url)
            self.assertEqual(opener.call_count, 2)
        with patch.object(j, 'urlopen', side_effect=[response(b'broken'), response(gzip.compress(b'[]'))]) as opener:
            self.assertEqual(j.fetch_json(url), [])
            self.assertEqual(opener.call_count, 2)

    def test_refresh_caches_hourly_and_preserves_data_on_upstream_failure(self):
        with tempfile.TemporaryDirectory() as state:
            result = self.seed(state)
            failed = Mock(side_effect=OSError('offline'))
            self.assertEqual(j.refresh(state, NOW, failed), result)
            failed.assert_not_called()
            def saved_data():
                return [(Path(state) / 'junavahti' / name).read_bytes() for name in ('day.json', 'history.json')]
            before = saved_data()
            with self.assertLogs(j.LOG, level='WARNING'):
                self.assertEqual(j.refresh(state, NOW + timedelta(days=1), failed), result)
            self.assertEqual(before, saved_data())
            failed.assert_called_once_with(j.API + '/trains/2026-12-09')
            self.assertEqual(j.refresh(state, NOW + timedelta(days=1, minutes=30), failed), result)
            self.assertEqual(failed.call_count, 1)
            with self.assertLogs(j.LOG, level='WARNING'):
                self.assertEqual(j.refresh(state, NOW + timedelta(days=1, hours=1), Mock(return_value=[])), result)
            self.assertEqual(before, saved_data())

    def test_refresh_revisits_overnight_arrivals_and_keeps_data_date(self):
        with tempfile.TemporaryDirectory() as state:
            initial = self.seed(state)
            trains = fixture()
            trains[1]['timeTableRows'][-1]['differenceInMinutes'] = 1
            reader = Mock(side_effect=[trains, STATIONS])
            result = j.refresh(state, NOW + timedelta(hours=1), reader)
            self.assertEqual(reader.call_count, 2)
            self.assertEqual(result['date'], initial['date'])
            self.assertEqual(result['totals']['Long-distance']['on_time_pct'], 100)
            history = json.loads((Path(state) / 'junavahti/history.json').read_text())
            self.assertEqual(list(history), [DAY])
            self.assertEqual(history, j.update_history({}, result))

    def test_csv_has_header_one_row_per_train_and_cancellation_gaps(self):
        text = j.csv_data(self.result())
        self.assertEqual(text.splitlines()[0], ','.join(j.CSV_FIELDS))
        rows = list(csv.DictReader(io.StringIO(text)))
        self.assertEqual(len(rows), 4)
        by_train = {row['train']: row for row in rows}
        self.assertEqual(by_train['IC2']['arrival_delay_minutes'], '16')
        self.assertEqual(by_train['IC4']['cancelled'], 'True')
        self.assertEqual(by_train['IC4']['arrival_delay_minutes'], '')

    def test_render_has_numbers_credit_metadata_history_and_unchanged_white_shell(self):
        result = self.result()
        text = j.render(result, j.update_history({}, result), site.page)
        for phrase in (j.TITLE, '8.12.2026', '50,0 %', '0,0 %', 'Junia peruttiin 1.',
                       'Fintraffic / digitraffic.fi', 'CC BY 4.0', 'Näin luvut lasketaan',
                       'ajallaan = alle 5 min myöhässä määränpäässä', 'Lataa data (CSV)',
                       '<header', '<footer', 'article-key-facts'):
            self.assertIn(phrase, text)
        self.assertIn('rel="canonical" href="' + j.ORIGIN + j.PATH + '"', text)
        self.assertIn('<meta property="og:description"', text)
        schema = json.loads(re.search(r'<script type="application/ld\+json">(.*?)</script>', text).group(1))
        self.assertEqual(schema['@type'], 'Dataset')
        self.assertEqual(schema['dateModified'], DAY)
        self.assertEqual(schema['temporalCoverage'], DAY)
        self.assertEqual(schema['name'], j.title(DAY))
        self.assertIn(f'<h1>{j.title(DAY)}</h1>', text)
        self.assertIn(f'<title>{j.title(DAY)}', text)
        self.assertIn('8.12.2026', j.summary(result))
        self.assertNotIn('eilen', text.lower())
        self.assertEqual(schema['license'], j.LICENSE)
        self.assertEqual(schema['creator']['name'], 'Fintraffic')
        self.assertNotIn('datePublished', schema)
        self.assertIn('25.11.2026', text)
        self.assertNotIn('<style', text)
        self.assertNotIn('style=', text)
        # Reuse the repository's existing white-background contract, unmodified.
        from test_white_background import WhitePageBackground
        WhitePageBackground().test_light_page_background_variables_are_white()
        from test_white_background import light_blocks, WHITE
        css = stylesheet_css()
        backgrounds = [value.strip() for _, body in light_blocks(css)
                       for value in re.findall(r'--bg\s*:\s*([^;}]+)', body)]
        self.assertTrue(backgrounds)
        self.assertTrue(all(value in WHITE for value in backgrounds))
        private = j.render(result, {}, site.page, public=False)
        self.assertIn('noindex,nofollow', private)
        self.assertNotIn('application/ld+json', private)
        self.assertNotIn('rel="canonical"', private)

    def test_full_site_build_discovery_csv_history_sitemap_and_failed_refresh(self):
        from news_mvp import publish
        with tempfile.TemporaryDirectory() as directory:
            state, output = Path(directory) / 'state', Path(directory) / 'site'
            self.seed(state)
            site.render_site(EmptyStore(), output, state, public=True)
            self.assertIn('href="/junavahti/"', (output / 'oppaat/index.html').read_text())
            self.assertTrue((output / 'junavahti/junavahti.csv').is_file())
            history = json.loads((output / 'data/junavahti-history.json').read_text())
            self.assertEqual(list(history), [DAY])
            before = (output / 'junavahti/index.html').read_bytes()
            with self.assertLogs(j.LOG, level='WARNING'):
                j.refresh(state, NOW + timedelta(days=1), Mock(side_effect=OSError('offline')))
            site.render_site(EmptyStore(), output, state, public=True)
            self.assertEqual((output / 'junavahti/index.html').read_bytes(), before)
            link = (output / 'oppaat/index.html').read_text()
            self.assertIn(j.title(DAY), link)
            self.assertNotIn('junien täsmällisyys eilen', link.lower())
            # Execute the actual sitemap assembly without article publication or network.
            tree = ast.parse(Path(publish.__file__).read_text())
            bundle = next(node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == 'public_bundle')
            start = next(i for i, node in enumerate(bundle.body) if isinstance(node, ast.Assign)
                         and any(isinstance(t, ast.Name) and t.id == 'listing_paths' for t in node.targets))
            end = next(i for i in range(start, len(bundle.body)) if isinstance(bundle.body[i], ast.Expr)
                       and any(isinstance(arg, ast.Constant) and arg.value == 'sitemap.xml' for arg in ast.walk(bundle.body[i])))
            code = compile(ast.Module(body=bundle.body[start:end + 1], type_ignores=[]), publish.__file__, 'exec')
            exec(code, dict(vars(publish), site=output, entries=[]))
            self.assertIn('<loc>' + j.ORIGIN + j.PATH + '</loc>', (output / 'sitemap.xml').read_text())
            (output / 'junavahti/index.html').unlink()
            exec(code, dict(vars(publish), site=output, entries=[]))
            self.assertNotIn(j.ORIGIN + j.PATH, (output / 'sitemap.xml').read_text())

    def test_empty_state_does_not_create_page_or_broken_discovery(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory)
            site.render_site(EmptyStore(), output, public=True)
            self.assertFalse((output / 'junavahti/index.html').exists())
            self.assertNotIn('href="/junavahti/"', (output / 'oppaat/index.html').read_text())

    def test_normal_site_refresh_command_fetches_before_building(self):
        import sys
        from contextlib import nullcontext
        from news_mvp import __main__ as cli
        with tempfile.TemporaryDirectory() as state:
            config = {'state_dir': state, 'backend': 'hermes'}
            with patch.object(sys, 'argv', ['news_mvp', 'site-refresh', '--config', 'unused.json']), \
                    patch.object(cli, 'load_config', return_value=config), \
                    patch.object(cli, 'single_tick', return_value=nullcontext(True)), \
                    patch.object(j, 'yesterday', return_value=DAY), \
                    patch.object(j, 'fetch_json', side_effect=[fixture(), STATIONS]) as reader, \
                    patch('news_mvp.publish.site_refresh', return_value={'status': 'prepared'}) as publisher, \
                    patch('sys.stdout', new_callable=io.StringIO):
                self.assertEqual(cli.main(), 0)
            self.assertEqual(reader.call_count, 2)
            self.assertTrue((Path(state) / 'junavahti/day.json').is_file())
            publisher.assert_called_once()

    def test_scheduled_snapshot_refresh_fetches_junavahti_under_the_tick_lock(self):
        from contextlib import nullcontext
        from news_mvp import live
        with tempfile.TemporaryDirectory() as state:
            config = {'enabled': True, 'backend': 'hermes', 'state_dir': state,
                      'frontpage_snapshots': True, 'discovery': {'family': 'news-reviewed-v2'}}
            with patch.object(live, 'load_config', return_value=config), \
                    patch.object(live, 'single_tick', return_value=nullcontext(True)), \
                    patch.object(live, 'guard'), patch('news_mvp.frontpage.refresh'), \
                    patch.object(j, 'yesterday', return_value=DAY), \
                    patch.object(j, 'fetch_json', side_effect=[fixture(), STATIONS]) as reader, \
                    patch.object(live, 'database', side_effect=RuntimeError('stop after snapshots')):
                with self.assertRaisesRegex(RuntimeError, 'stop after snapshots'):
                    live._live_tick('unused.json')
            self.assertEqual(reader.call_count, 2)
            self.assertTrue((Path(state) / 'junavahti/day.json').is_file())
