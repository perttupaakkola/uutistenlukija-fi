import csv
import io
import unittest
from datetime import date, datetime
from zoneinfo import ZoneInfo

from news_mvp import avoimet_ovet as guide_module

PATH = '/oppaat/avoimet-ovet-2027/'
TITLE = 'Avoimet ovet ja esittelyillat kunnittain'


def at(day):
    return datetime.fromisoformat(day + 'T09:00').replace(tzinfo=ZoneInfo('Europe/Helsinki'))


class OpenDayGuide(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = guide_module.rows()
        cls.guide = guide_module.guide(PATH, 'https://uutistenlukija.fi', at('2026-12-30'))
        cls.body = dict(cls.guide['sections'])

    def test_every_event_has_a_date_a_clock_format_and_a_source(self):
        self.assertGreaterEqual(len({r['kunta'] for r in self.rows}), 95)
        for row in self.rows:
            for event in row['tilaisuudet']:
                with self.subTest(school=row['koulu'], day=event['pvm']):
                    self.assertIn(row['laji'], guide_module.KINDS)
                    self.assertTrue(date(2027, 1, 7) <= date.fromisoformat(event['pvm']) <= date(2027, 3, 16))
                    self.assertTrue((event.get('url') or row['url']).startswith('http'))
                    for key in ('klo', 'loppu'):
                        if event.get(key):
                            self.assertRegex(event[key], r'^(?:[7-9]|1\d|2[01])\.[0-5]\d$')
                    if event.get('loppu'):
                        self.assertLess(float(event['klo']), float(event['loppu']))

    def test_checked_facts(self):
        def events(town, school):
            return {(e['pvm'], e.get('klo')) for r in self.rows if (r['kunta'], r['koulu']) == (town, school) for e in r['tilaisuudet']}
        self.assertEqual(events('Tampere', 'Kalevan lukio'), {('2027-01-20', '18.00')})
        self.assertIn(('2027-01-23', '9.30'), events('Tampere', 'Sammon keskuslukio'))
        self.assertIn(('2027-01-13', '18.00'), events('Turku', 'Puolalanmäen lukio'))
        # The lead names Espoo's two joint afternoons and Turku's range.
        city = [r for r in self.rows if r['kunta'] == 'Espoo' and r['koulu'].endswith('n lukio') and 'steiner' not in r['koulu']]
        self.assertGreaterEqual(len(city), 9)
        for row in city:
            self.assertLessEqual({('2027-01-14', '13.30'), ('2027-01-19', '13.30')}, events('Espoo', row['koulu']), row['koulu'])
        evenings = [e['pvm'] for r in self.rows if r['kunta'] == 'Turku' and r['laji'] == 'lukio' for e in r['tilaisuudet']
                    if 'ilta' in e['nimi'] and 'iltapäivä' not in e['nimi']]
        self.assertEqual((min(evenings), max(evenings)), ('2027-01-12', '2027-01-26'))
        saturday = {r['koulu'] for r in self.rows if r['kunta'] == 'Tampere' and r['laji'] == 'lukio'
                    for e in r['tilaisuudet'] if e['pvm'] == '2027-01-23' and e['nimi'] == 'avoimet ovet'}
        self.assertGreaterEqual(len(saturday), 4)

    def test_an_evening_for_everyone_is_not_hidden_among_many_visits(self):
        # 30.12.2026: Vamia's information evening and Forssa's open day were only counted in "14 alakohtaista tutustumista".
        page = self.body[TITLE]
        for text in ('ke 20.1. klo 17–19 <a href="https://vamia.fi/yhteishaun-infoilta', 'to 28.1. klo 11–15 avoimet ovet (yhteishakuinfo'):
            self.assertIn(text, page)
        self.assertIn('Lisäksi 14 alakohtaista tutustumista', page)
        later = dict(guide_module.guide(PATH, 'https://uutistenlukija.fi', at('2027-01-21'))['sections'])[TITLE]
        self.assertNotIn('Sepänkyläntie', later)

    def test_passed_days_leave_the_page(self):
        later = dict(guide_module.guide(PATH, 'https://uutistenlukija.fi', at('2027-01-21'))['sections'])[TITLE]
        self.assertIn('Kalevan lukio', self.body[TITLE])
        self.assertNotIn('Kalevan lukio', later)
        self.assertIn('Sammon keskuslukio', later)
        over = guide_module.guide(PATH, 'https://uutistenlukija.fi', at('2027-03-17'))
        self.assertIn('past_notice', over)
        self.assertNotIn('<h3>', dict(over['sections'])[TITLE])

    def test_page_and_csv_hold_every_school(self):
        page = self.body[TITLE]
        towns = {r['kunta'] for r in self.rows}
        self.assertEqual(page.count('<h3>'), len(towns))
        self.assertEqual(len({guide_module.anchor(t) for t in towns}), len(towns))
        lines = list(csv.DictReader(io.StringIO(self.guide['downloads'][guide_module.CSV_NAME]), delimiter=';'))
        self.assertEqual(len(lines), sum(len(r['tilaisuudet']) for r in self.rows))
        self.assertIn('ke 20.1. klo 18', page)


if __name__ == '__main__':
    unittest.main()
