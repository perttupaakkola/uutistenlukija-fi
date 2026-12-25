import json
import tempfile
import unittest
from datetime import datetime, timezone, timedelta
from pathlib import Path
from unittest.mock import Mock

from news_mvp import frontpage as f, site

NOW = datetime(2026, 9, 24, 12, tzinfo=timezone.utc)
WEATHER = {'properties': {'meta': {'updated_at': NOW.isoformat(), 'units': {'air_temperature': 'celsius'}},
                         'timeseries': [{'time': NOW.isoformat(), 'data': {'instant': {'details': {'air_temperature': 8.5, 'wind_speed': 3}}}}]}}
MARKETS = b'<Envelope><Cube><Cube time="2026-09-24"><Cube currency="USD" rate="1.13"/><Cube currency="SEK" rate="11.26"/><Cube currency="GBP" rate="0.85"/></Cube></Cube></Envelope>'
FINNISH_INFLATION = {'class':'dataset','source':'Statistics Finland, consumer price index',
    'id':['timeperiod_m','contentscode'],'size':[1,1],
    'dimension':{'timeperiod_m':{'category':{'index':{'2026M08':0}}},
                 'contentscode':{'category':{'index':{'Vuosimuutos':0},
                                             'unit':{'Vuosimuutos':{'base':'per cent'}}}}},
    'updated':NOW.isoformat(),'value':[2.2]}


class FrontpageData(unittest.TestCase):
    def test_homepage_meta_uses_compact_date_with_semantic_datetime(self):
        rendered = site.front_time_html("2026-11-03T09:29:00Z")
        self.assertEqual(
            rendered,
            '<time datetime="2026-11-03T09:29:00Z">3.11. klo 11.29</time>',
        )
        self.assertNotIn("2026</time>", rendered)

    def test_snapshots_cache_source_times_and_survive_provider_failure(self):
        with tempfile.TemporaryDirectory() as state:
            reader = Mock(side_effect=lambda url: MARKETS if url == f.ECB_URL else
                          json.dumps(FINNISH_INFLATION if url == f.STATFI_URL else WEATHER).encode())
            snapshot = f.refresh(state, NOW, reader)
            self.assertEqual(reader.call_count, 4)
            self.assertEqual(set(snapshot), {'helsinki', 'markets', 'finnish_inflation'})
            self.assertEqual(snapshot['markets']['date'], '2026-09-24')
            self.assertEqual(snapshot['finnish_inflation']['value'], 2.2)
            self.assertEqual(snapshot['helsinki']['updated_at'], NOW.isoformat())
            reader.reset_mock()
            self.assertEqual(f.refresh(state, NOW + timedelta(minutes=30), reader), snapshot)
            reader.assert_called_once_with('https://alerts.fmi.fi/cap/feed/atom_fi-FI.xml')
            failed = Mock(side_effect=OSError('private upstream details'))
            self.assertEqual(f.refresh(state, NOW + timedelta(hours=7), failed), snapshot)
            self.assertNotIn('private', Path(state, 'frontpage-data.json').read_text())
            self.assertEqual(f.load(state), snapshot)

    def test_statfin_unit_name_of_the_november_2026_release_is_accepted(self):
        # The table's unit became "change percentage"; every figure after September was silently refused.
        renamed = json.loads(json.dumps(FINNISH_INFLATION))
        renamed['dimension']['contentscode']['category']['unit']['Vuosimuutos']['base'] = 'change percentage'
        self.assertEqual(f.parse_inflation(json.dumps(renamed))['value'], 2.2)
        renamed['dimension']['contentscode']['category']['unit']['Vuosimuutos']['base'] = 'index points'
        with self.assertRaises(ValueError): f.parse_inflation(json.dumps(renamed))

    def test_a_failing_source_leaves_its_reason_until_it_works_again(self):
        # 25 Dec 2026: warnings stood still for six hours and nothing recorded why.
        with tempfile.TemporaryDirectory() as folder:
            state = Path(folder)
            answers = {f.HELSINKI_URL: json.dumps(WEATHER).encode(), f.ECB_URL: MARKETS,
                       f.STATFI_URL: json.dumps(FINNISH_INFLATION).encode()}
            def read(url):
                return answers.get(url, b'<feed/>')
            f.refresh(state, NOW, read)
            first = json.loads((state/f.FAILURES_FILE).read_text())
            self.assertEqual(list(first), ['warnings'])
            self.assertIn('Unexpected FMI feed', first['warnings']['error'])
            self.assertEqual((state/'frontpage-failed-warnings.raw').read_bytes(), b'<feed/>')
            f.refresh(state, NOW + timedelta(hours=1), read)
            second = json.loads((state/f.FAILURES_FILE).read_text())
            self.assertEqual(second['warnings']['since'], NOW.isoformat())
            self.assertNotEqual(second['warnings']['tried'], first['warnings']['tried'])
            self.assertNotIn('Unexpected', (state/'frontpage-data.json').read_text())
            f.record_failures(state, {}, {}, NOW + timedelta(hours=2))
            self.assertEqual(json.loads((state/f.FAILURES_FILE).read_text()), {})

    def test_stale_future_and_unavailable_data_are_not_current(self):
        item = f.parse_weather(json.dumps(WEATHER))
        self.assertIsNotNone(f.current_weather(item, NOW))
        self.assertIsNone(f.current_weather(item, NOW + timedelta(hours=19)))
        self.assertIsNone(f.current_weather(item, NOW - timedelta(hours=1)))
        self.assertIsNone(f.current_weather({}, NOW))
        market = f.parse_markets(MARKETS)
        self.assertTrue(f.current_markets(market, NOW + timedelta(days=2)))
        self.assertFalse(f.current_markets(market, NOW + timedelta(days=8)))
        self.assertFalse(f.current_markets(market, NOW - timedelta(days=1)))
        inflation = f.parse_inflation(json.dumps(FINNISH_INFLATION))
        self.assertTrue(f.current_inflation(inflation, NOW))
        self.assertFalse(f.current_inflation(inflation, NOW + timedelta(days=51)))
        self.assertFalse(f.current_inflation(inflation, NOW - timedelta(days=1)))
        text = (lambda data, now: f.weather(data, now)+f.markets(data, now)+f.header_data(data))({'helsinki': item, 'markets': market}, NOW + timedelta(days=8))
        self.assertNotIn('class="portal-weather"', text)
        self.assertIn('Valuuttakurssit eivät ole nyt saatavilla', text)
        self.assertNotIn('<dd>', text)

    def test_units_validation_and_no_script_injection(self):
        broken = json.loads(json.dumps(WEATHER))
        broken['properties']['meta']['units']['air_temperature'] = 'fahrenheit'
        with self.assertRaises(ValueError): f.parse_weather(json.dumps(broken))
        with self.assertRaises(ValueError): f.parse_markets(MARKETS.replace(b'1.13', b'NaN'))
        with self.assertRaises(ValueError): f.parse_markets(b'<Envelope/>')
        bad = json.loads(json.dumps(FINNISH_INFLATION));bad['source'] = 'untrusted'
        with self.assertRaises(ValueError): f.parse_inflation(json.dumps(bad))
        bad = json.loads(json.dumps(FINNISH_INFLATION));bad['value'] = [float('nan')]
        with self.assertRaises(ValueError): f.parse_inflation(json.dumps(bad))
        text = (lambda data, now: f.weather(data, now)+f.markets(data, now)+f.header_data(data))({'unexpected': '</script><script>alert(1)</script>'}, NOW)
        self.assertNotIn('<script>alert', text)
        self.assertNotIn('class="portal-weather"', text)
        self.assertIn('Valuuttakurssit eivät ole nyt saatavilla', text)
        self.assertNotIn('weather-city', text)

    def test_readable_real_values_with_source_date(self):
        text = (lambda data, now: f.weather(data, now)+f.markets(data, now)+f.header_data(data))({'helsinki': f.parse_weather(json.dumps(WEATHER)), 'markets': f.parse_markets(MARKETS), 'finnish_inflation':f.parse_inflation(json.dumps(FINNISH_INFLATION))}, NOW)
        self.assertIn('°C', text)
        self.assertIn('<small id="weather-city">Helsinki</small>', text)
        self.assertNotIn('ennuste</small>', text)
        self.assertIn('title="Sääennuste: MET Norway, CC BY 4.0 (lämpötila pyöristetty)"', text)
        self.assertIn('24.09.2026', text)
        self.assertIn('1,1300', text)
        self.assertIn('11,2600', text)
        self.assertIn('0,8500', text)
        self.assertIn('1 euro', text)
        self.assertNotIn('ei reaaliaikainen', text)
        self.assertIn('Suomen inflaatio', text)
        self.assertIn('2,2 %', text)
        self.assertIn('Tilastokeskus', text)
        self.assertIn('CC BY 4.0', text)

    def test_audited_wrong_image_excluded_without_mutating_provenance(self):
        image = {'sha256': next(iter(site.EXCLUDED_IMAGES)), 'alt': 'municipality'}
        self.assertIsNone(site.display_image(image))
        self.assertEqual(image['alt'], 'municipality')
        sha = next(iter(site.IMAGE_ALT_CORRECTIONS))
        image = {'sha256': sha, 'alt': 'flight', 'credit': 'original credit'}
        shown = site.display_image(image)
        self.assertEqual(shown['credit'], image['credit'])
        self.assertNotEqual(shown['alt'], image['alt'])

    def test_asset_urls_change_with_content_and_version_all_shell_dependencies(self):
        from unittest.mock import patch
        import re
        first = site.page('T', 'Body', '/')
        urls = re.findall(r'(?:src|href)="([^"]+\.(?:css|js)[^"]*)"', first)
        self.assertEqual(len(urls), 6)
        self.assertEqual(sum(url.endswith('/style.css') for url in urls), 1)
        self.assertEqual(sum(url.endswith('/header.js') for url in urls), 1)
        self.assertTrue(all(re.search(r'/versioned/[0-9a-f]{12}/', url) for url in urls))

        self.assertEqual(sum('.css' in url for url in urls),1)

        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            from news_mvp import styles
            for name in styles.SOURCES:
                source=root/'static'/name;source.parent.mkdir(parents=True,exist_ok=True);source.write_text('')
            path=root/'static'/styles.SOURCES[1]
            path.write_text('body{color:red}')
            with patch.object(site, 'ROOT', root):
                before = site.asset_url('mvp-assets', 'style.css')
                self.assertEqual(before, site.asset_url('mvp-assets', 'style.css'))
                path.write_text('body{color:blue}')
                after = site.asset_url('mvp-assets', 'style.css')
                self.assertNotEqual(before, after)
                self.assertEqual(before.rsplit('/',1)[1], after.rsplit('/',1)[1])
