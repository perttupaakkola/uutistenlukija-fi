"""Verify live site-refresh and render paths refresh regional weather into header-data.json."""
import io
import json
import sys
import tempfile
import unittest
from contextlib import nullcontext
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import Mock, patch

from news_mvp import __main__ as cli, frontpage, publish, site
from news_mvp.store import database
import test_site_refresh as base

NOW = datetime(2026, 12, 18, 15, 0, tzinfo=timezone.utc)


def _met_payload(temp=1.5, updated='2026-12-18T14:30:00Z'):
    return json.dumps({
        'properties': {
            'meta': {'updated_at': updated, 'units': {'air_temperature': 'celsius'}},
            'timeseries': [
                {'time': '2026-12-18T15:00:00Z', 'data': {'instant': {'details': {'air_temperature': temp, 'wind_speed': 4.0}}}},
                {'time': '2026-12-18T16:00:00Z', 'data': {'instant': {'details': {'air_temperature': temp - 0.5, 'wind_speed': 3.5}}}},
            ],
        }
    }).encode()


def _ecb_payload():
    return (
        b'<gesmes:Envelope xmlns:gesmes="http://www.gesmes.org/xml/2002-08-01" '
        b'xmlns="http://www.ecb.int/vocabulary/2002-08-01/eurofxref">'
        b'<Cube><Cube time="2026-12-18">'
        b'<Cube currency="USD" rate="1.0510"/>'
        b'<Cube currency="SEK" rate="11.4500"/>'
        b'<Cube currency="GBP" rate="0.8310"/>'
        b'</Cube></Cube></gesmes:Envelope>'
    )


def _statfi_payload():
    return json.dumps({
        'updated': '2026-12-14T06:00:00Z',
        'dimension': {'Kuukausi': {'category': {'index': {'2026M11': 0}}}},
        'value': [1.2],
    }).encode()


class RegionalWeatherRefreshTests(unittest.TestCase):
    def test_refresh_if_enabled_respects_config_and_swallows_errors(self):
        with tempfile.TemporaryDirectory() as state:
            with patch.object(frontpage, 'refresh', return_value={'regions': {'1': {}}}) as mock_refresh:
                self.assertIsNone(frontpage.refresh_if_enabled({'state_dir': state, 'backend': 'hermes'}))
                self.assertIsNone(frontpage.refresh_if_enabled(
                    {'state_dir': state, 'backend': 'hermes', 'frontpage_snapshots': False}))
                self.assertIsNone(frontpage.refresh_if_enabled(
                    {'state_dir': state, 'backend': 'fixture', 'frontpage_snapshots': True}))
                mock_refresh.assert_not_called()

                res = frontpage.refresh_if_enabled(
                    {'state_dir': state, 'backend': 'hermes', 'frontpage_snapshots': True})
                self.assertEqual(res, {'regions': {'1': {}}})
                mock_refresh.assert_called_once_with(state)

            with patch.object(frontpage, 'refresh', side_effect=OSError('upstream timeout')):
                self.assertIsNone(frontpage.refresh_if_enabled(
                    {'state_dir': state, 'backend': 'hermes', 'frontpage_snapshots': True}))

    def test_cli_site_refresh_refreshes_frontpage_before_publish_when_enabled(self):
        with tempfile.TemporaryDirectory() as state:
            order = []
            config = {'state_dir': state, 'backend': 'hermes', 'frontpage_snapshots': True}
            with patch.object(sys, 'argv', ['news_mvp', 'site-refresh', '--config', 'unused.json']), \
                    patch.object(cli, 'load_config', return_value=config), \
                    patch.object(cli, 'single_tick', return_value=nullcontext(True)), \
                    patch.object(frontpage, 'refresh', side_effect=lambda s: order.append(('frontpage', s))), \
                    patch('news_mvp.junavahti.refresh', side_effect=lambda s: order.append(('junavahti', s))), \
                    patch('news_mvp.publish.site_refresh',
                          side_effect=lambda c, p: (order.append(('site_refresh', c['state_dir'])), {'status': 'prepared'})[1]), \
                    patch('sys.stdout', new_callable=io.StringIO):
                self.assertEqual(cli.main(), 0)
            self.assertEqual(order, [('frontpage', state), ('junavahti', state), ('site_refresh', state)])

    def test_cli_render_refreshes_and_passes_snapshot_with_regions(self):
        with tempfile.TemporaryDirectory() as tmp:
            state = Path(tmp) / 'state'
            out = Path(tmp) / 'site'
            state.mkdir()
            config = {'state_dir': state, 'output_dir': out, 'backend': 'hermes', 'frontpage_snapshots': True}

            def fake_refresh(state_dir):
                snapshot = {
                    'helsinki': {
                        'updated_at': '2026-12-18T14:30:00+00:00',
                        'hours': [{'time': '2026-12-18T15:00:00+00:00', 'temperature': 1.0}],
                        'fetched_at': NOW.isoformat(),
                    },
                    'regions': {
                        str(code): {
                            'city': city,
                            'updated_at': '2026-12-18T14:30:00+00:00',
                            'hours': [{'time': '2026-12-18T15:00:00+00:00', 'temperature': float(code)}],
                            'fetched_at': NOW.isoformat(),
                        }
                        for code, (city, _lat, _lon) in frontpage.REGION_CITIES.items()
                    },
                }
                (Path(state_dir) / 'frontpage-data.json').write_text(json.dumps(snapshot))
                return snapshot

            with patch.object(sys, 'argv', ['news_mvp', 'render', '--config', 'unused.json']), \
                    patch.object(cli, 'load_config', return_value=config), \
                    patch.object(cli, 'single_tick', return_value=nullcontext(True)), \
                    patch.object(frontpage, 'refresh', side_effect=fake_refresh) as mock_refresh, \
                    patch('news_mvp.junavahti.refresh'), \
                    patch('sys.stdout', new_callable=io.StringIO):
                self.assertEqual(cli.main(), 0)
            mock_refresh.assert_called_once_with(state)
            header = json.loads((out / 'assets' / frontpage.HEADER_FILE).read_text(encoding='utf-8'))
            self.assertIn('helsinki', header)
            self.assertEqual(len(header.get('regions', {})), len(frontpage.REGION_CITIES))
            self.assertEqual(header['regions']['6']['city'], 'Tampere')

    def test_pre_j_cache_with_fresh_helsinki_populates_all_19_regions_and_header_data(self):
        with tempfile.TemporaryDirectory() as tmp:
            state = Path(tmp) / 'state'
            out = Path(tmp) / 'site'
            state.mkdir()
            # Pre-J state: fresh Helsinki + markets + inflation, NO 'regions' key.
            fresh_ts = (NOW - timedelta(minutes=10)).isoformat()
            pre_j = {
                'helsinki': {
                    'updated_at': '2026-12-18T14:30:00+00:00',
                    'hours': [{'time': '2026-12-18T15:00:00+00:00', 'temperature': 2.0}],
                    'fetched_at': fresh_ts,
                },
                'markets': {
                    'date': '2026-12-18',
                    'rates': {'USD': 1.05, 'SEK': 11.45, 'GBP': 0.83},
                    'fetched_at': fresh_ts,
                },
                'finnish_inflation': {
                    'month': '2026M11',
                    'value': 1.2,
                    'updated_at': '2026-12-14T06:00:00+00:00',
                    'fetched_at': fresh_ts,
                },
            }
            (state / 'frontpage-data.json').write_text(json.dumps(pre_j))
            fetched_urls = []

            def fake_reader(url):
                fetched_urls.append(url)
                if url == frontpage.ECB_URL:
                    return _ecb_payload()
                if url == frontpage.STATFI_URL:
                    return _statfi_payload()
                return _met_payload(temp=-3.0)

            refreshed = frontpage.refresh(state, NOW, fake_reader, include_regions=True)
            # Helsinki/markets/inflation were fresh; region 1 reuses Helsinki -> 18 regional fetches plus the current CAP check.
            self.assertEqual(len(fetched_urls), len(frontpage.REGION_CITIES))
            self.assertEqual(len(refreshed.get('regions', {})), len(frontpage.REGION_CITIES))
            self.assertEqual(refreshed['regions']['1']['hours'][0]['temperature'], 2.0)

            # A second refresh reuses forecasts but still checks current CAP data.
            second_urls = []
            frontpage.refresh(state, NOW + timedelta(minutes=1), lambda u: second_urls.append(u), include_regions=True)
            self.assertEqual(second_urls, ['https://alerts.fmi.fi/cap/feed/atom_fi-FI.xml'])

            with database(state) as store:
                site.render_site(store, out, state, public=True, snapshot=frontpage.load(state))
            header = json.loads((out / 'mvp-assets' / frontpage.HEADER_FILE).read_text(encoding='utf-8'))
            self.assertIn('helsinki', header)
            self.assertEqual(len(header.get('regions', {})), len(frontpage.REGION_CITIES))
            self.assertEqual(header['regions']['17']['city'], 'Oulu')


class DirectSiteRefreshFrontpageTests(unittest.TestCase):
    setUp = base.SiteRefreshTests.setUp
    shell = base.SiteRefreshTests.shell

    def test_publish_site_refresh_refreshes_regions_into_live_bundle_when_enabled(self):
        self.case.config['frontpage_snapshots'] = True
        self.case.cfg.write_text(json.dumps(self.case.config))
        calls = []

        def fake_refresh(state_dir):
            snapshot = {
                'helsinki': {
                    'updated_at': '2026-12-18T14:30:00+00:00',
                    'hours': [{'time': '2026-12-18T15:00:00+00:00', 'temperature': 1.5}],
                    'fetched_at': NOW.isoformat(),
                },
                'regions': {
                    str(code): {
                        'city': city,
                        'updated_at': '2026-12-18T14:30:00+00:00',
                        'hours': [{'time': '2026-12-18T15:00:00+00:00', 'temperature': -2.0}],
                        'fetched_at': NOW.isoformat(),
                    }
                    for code, (city, _lat, _lon) in frontpage.REGION_CITIES.items()
                },
            }
            (Path(state_dir) / 'frontpage-data.json').write_text(json.dumps(snapshot))
            return snapshot

        with patch.object(publish, 'guard'), \
                patch.object(publish, 'cmd', side_effect=self.shell(calls)), \
                patch.object(publish, 'api', return_value={'object': {'sha': base.REMOTE}}), \
                patch.object(publish, 'make_commit', return_value=base.REMOTE), \
                patch.object(publish, 'matching_runs', return_value=[]), \
                patch.object(frontpage, 'refresh', side_effect=fake_refresh) as mock_refresh:
            result = publish.site_refresh(self.case.config, self.case.cfg)
        self.assertEqual(result['status'], 'dispatched')
        mock_refresh.assert_called_once_with(self.case.config['state_dir'])
        header = json.loads(
            (self.case.state / 'live-site' / 'mvp-assets' / frontpage.HEADER_FILE).read_text(encoding='utf-8')
        )
        self.assertIn('helsinki', header)
        self.assertEqual(len(header.get('regions', {})), len(frontpage.REGION_CITIES))
        self.assertEqual(header['regions']['6']['city'], 'Tampere')
        self.assertEqual(header['regions']['19']['city'], 'Rovaniemi')

    def test_publish_site_refresh_survives_frontpage_outage(self):
        self.case.config['frontpage_snapshots'] = True
        self.case.cfg.write_text(json.dumps(self.case.config))
        calls = []
        with patch.object(publish, 'guard'), \
                patch.object(publish, 'cmd', side_effect=self.shell(calls)), \
                patch.object(publish, 'api', return_value={'object': {'sha': base.REMOTE}}), \
                patch.object(publish, 'make_commit', return_value=base.REMOTE), \
                patch.object(publish, 'matching_runs', return_value=[]), \
                patch.object(frontpage, 'refresh', side_effect=RuntimeError('MET Norway down')) as mock_refresh:
            result = publish.site_refresh(self.case.config, self.case.cfg)
        self.assertEqual(result['status'], 'dispatched')
        mock_refresh.assert_called_once()


if __name__ == '__main__':
    unittest.main()
