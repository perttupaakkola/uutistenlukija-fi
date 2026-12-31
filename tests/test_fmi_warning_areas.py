"""25 Dec 2026: one FMI warning limited to named municipalities blanked every weather warning for 6 h."""
import gzip
import io
import json
import unittest
import xml.etree.ElementTree as ET
from contextlib import redirect_stderr
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from news_mvp import current_alerts, current_facts, frontpage

FIX = Path(__file__).parent / 'fixtures/current_facts'
MORNING = datetime(2026, 12, 25, 6, 49, tzinfo=timezone.utc)
NOON = datetime(2026, 12, 25, 12, 38, tzinfo=timezone.utc)
CAP = current_alerts.CAP


def titles(data):
    return {code: sorted(row['title'].split(':')[1].split(',')[0].strip() for row in rows)
            for code, rows in data['regions'].items() if rows}


class FmiWarningAreas(unittest.TestCase):
    def test_the_real_morning_feed_with_only_municipalities_is_read(self):
        """FMI's own 06:41 UTC messages; the old code refused all six ('Unmapped CAP warning area')."""
        data = current_alerts.parse((FIX / 'fmi_municipalities_20261225_0642.xml').read_bytes(), MORNING)
        shown = titles(data)
        for region in ('17', '19'):
            self.assertIn('Paikoin Pohjois-Pohjanmaa ja Lappi', shown[region])
        self.assertNotIn('Paikoin Pohjois-Pohjanmaa ja Lappi', shown['18'])
        self.assertIn('Maan pohjois- ja paikoin keskiosa', shown['13'])
        self.assertEqual(data['regions']['1'], [])  # read in full: no warnings in Uusimaa is a fact

    def test_municipalities_beside_a_whole_region_are_not_lost(self):
        """The real 12:32 feed: Kainuu whole, Lapland and North Ostrobothnia by municipality."""
        shown = titles(current_alerts.parse((FIX / 'fmi_mixed_areas_20261225_1233.xml').read_bytes(), NOON))
        self.assertEqual({code for code, rows in shown.items() if 'Paikoin maan pohjoisosa' in rows}, {'17', '18', '19'})

    def test_every_kind_of_area_fmi_used_in_2026(self):
        shapes = json.loads((FIX / 'fmi_area_shapes_2026.json').read_text())
        self.assertGreater(len(shapes), 25)
        for shape in shapes:
            for name, codes in shape['areas']:
                area = ET.Element(CAP + 'area')
                ET.SubElement(area, CAP + 'areaDesc').text = name
                for kind, value in codes:
                    code = ET.SubElement(area, CAP + 'geocode')
                    ET.SubElement(code, CAP + 'valueName').text = kind
                    ET.SubElement(code, CAP + 'value').text = value
                with self.subTest(warning=shape['headline'], area=name):
                    self.assertEqual(len(current_alerts.area_regions(area)), 0 if shape['code'].startswith('sea') else 1)

    def _with_area(self, name, code):
        root = ET.fromstring((FIX / 'fmi_municipalities_20261225_0642.xml').read_bytes())
        for info in root.iter(CAP + 'info'):
            if 'Paikoin Pohjois-Pohjanmaa' in info.findtext(CAP + 'headline'):
                info.find(CAP + 'eventCode/' + CAP + 'value').text = code
                for area in info.findall(CAP + 'area'):
                    info.remove(area)
                ET.SubElement(ET.SubElement(info, CAP + 'area'), CAP + 'areaDesc').text = name
        return ET.tostring(root)

    def test_one_unknown_place_costs_neither_the_other_warnings_nor_an_all_clear(self):
        log = io.StringIO()
        with redirect_stderr(log):
            data = current_alerts.parse(self._with_area('Uusi alue', 'trafficWeather'), MORNING)
        self.assertIn('FMI warning area not recognised: Uusi alue', log.getvalue())
        self.assertIn('Maan pohjoisosa', titles(data)['19'])
        self.assertIsNone(data['regions']['1'])
        header = json.loads(frontpage.header_data({'warnings': data}))
        self.assertIsNone(header['warnings']['regions']['1'])  # the pages answer "not available"
        text = json.dumps({'day': '2026-12-25', 'roads': {}})
        shown = current_facts.shown(header, json.loads(text))
        self.assertIsNone(current_facts._in_force(shown['warnings'], MORNING)['1'])
        # A later full reading is a change readers must get.
        full = current_alerts.parse((FIX / 'fmi_municipalities_20261225_0642.xml').read_bytes(), MORNING)
        published = {'sha256': 'x', 'shown': json.loads(json.dumps(shown)), 'warnings_fetched_at': data['fetched_at']}
        self.assertEqual(current_facts.changed({'warnings': full}, published, MORNING), 'warnings')

    def _damaged(self, damage, every=False):
        root = ET.fromstring((FIX / 'fmi_municipalities_20261225_0642.xml').read_bytes())
        for alert in root.iter(CAP + 'alert'):
            info = next(i for i in alert.findall(CAP + 'info') if i.findtext(CAP + 'language') == 'fi-FI')
            if every or 'Paikoin Pohjois-Pohjanmaa' in info.findtext(CAP + 'headline'):
                damage(alert, info)
        return ET.tostring(root)

    def test_one_unreadable_warning_never_hides_the_others(self):
        def set_text(name, value):
            return lambda alert, info: setattr(info.find(CAP + name), 'text', value)
        def odd_reference(alert, info):
            found = alert.find(CAP + 'references')
            (ET.SubElement(alert, CAP + 'references') if found is None else found).text = 'x'
        damages = {'no Finnish text': lambda alert, info: alert.remove(info),
                   'no end': lambda alert, info: info.remove(info.find(CAP + 'expires')),
                   'odd time': set_text('expires', 'huomenna'), 'other page': set_text('web', 'https://example.invalid/'),
                   'no headline': set_text('headline', ''),
                   'no sender time': lambda alert, info: alert.remove(alert.find(CAP + 'sent')),
                   'odd reference': odd_reference}
        for name, damage in damages.items():
            with self.subTest(name):
                log = io.StringIO()
                with redirect_stderr(log):
                    data = current_alerts.parse(self._damaged(damage), MORNING)
                self.assertIn('unreadable warning', log.getvalue())
                self.assertIn('Maan pohjoisosa', titles(data)['19'])
                self.assertIsNone(data['regions']['1'], 'an unread warning may be here: never "no warnings"')
                with self.assertRaises(ValueError):
                    current_alerts.parse(self._damaged(damage, every=True), MORNING)

    def test_all_sea_warnings_are_known_to_have_no_region(self):
        for code in ('seaThunderstorm', 'seaWaterHeight', 'seaWind'):
            data = current_alerts.parse(self._with_area('Saimaan pohjoisosa', code), MORNING)
            self.assertEqual(data['regions']['1'], [])

    def test_fmi_biggest_issue_of_2026_fits(self):
        """15 Apr 2026: 8.5 MB. The old 2 MB limit would have failed on 121 days of the year."""
        raw = b'<feed>' + b' ' * 8_503_183 + b'</feed>'

        class Response(io.BytesIO):
            headers = {'Content-Encoding': 'gzip'}
        with patch.object(current_alerts, 'urlopen', return_value=Response(gzip.compress(raw))):
            self.assertEqual(current_alerts.fetch(), raw)
        with patch.object(current_alerts, 'urlopen', return_value=Response(gzip.compress(raw))), \
                patch.object(current_alerts, 'MAX_FEED', 8_000_000), self.assertRaises(ValueError):
            current_alerts.fetch()


    def test_a_storm_day_keeps_its_warnings_on_the_pages(self):
        """27 June 2026: 16 messages, 132 regional warnings; the page file dropped them all at 80 kB."""
        hours = [{'time': (MORNING + timedelta(hours=n)).isoformat(), 'temperature': 1.5, 'wind': 2.5,
                  'symbol_code': 'lightrainshowers_polartwilight'} for n in range(60)]
        forecast = {'updated_at': MORNING.isoformat(), 'hours': hours}
        row = {'id': 'urn:oid:2.49.0.1.246.0.0.2026.30976378.213382270480674612311590118030263847488',
               'title': 'Keltainen raju ukonilma: Maan etelä- ja keskiosa sekä paikoin Kainuu, la 15.00 - su 3.00',
               'path': current_alerts.SOURCE, 'valid_from': MORNING.isoformat(), 'valid_until': NOON.isoformat()}
        regions = {str(code): [row] * 8 for code in current_alerts.REGIONS}
        header = json.loads(frontpage.header_data({
            'warnings': {'fetched_at': MORNING.isoformat(), 'updated_at': MORNING.isoformat(), 'regions': regions},
            'helsinki': forecast, 'regions': {code: forecast for code in regions}}))
        self.assertEqual(len(header['warnings']['regions']['19']), 8)
        self.assertEqual(len(header['regions']['19']['hours']), 24)  # forecasts give way first


class ServiceData(unittest.TestCase):
    def test_the_real_november_inflation_answer_is_read(self):
        data = frontpage.parse_inflation((FIX / 'statfi_inflation_202611.json').read_bytes())
        self.assertEqual((data['month'], data['value']), ('2026M11', 3.2))


if __name__ == '__main__':
    unittest.main()
