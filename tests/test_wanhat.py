"""Wanhojen tanssit and penkkarit 2027 in the school dates guide: rows, wording and the day the section ends."""
import re
import unittest
from datetime import date, datetime, timedelta

from news_mvp import kunnallisvero, wanhat
from news_mvp.guide_dates import FI
from news_mvp.hiihtoloma import guide

PATH, ORIGIN = '/oppaat/koulujen-loma-ajat-2026-2027/', 'https://uutistenlukija.fi'


def titles(moment):
    return [title for title, _ in guide(PATH, ORIGIN, moment)['sections']]


class Wanhat(unittest.TestCase):
    def setUp(self):
        self.rows = wanhat.schools()
        self.text = re.sub(r'<[^>]+>', '', wanhat.section().replace('<br>', ': '))

    def test_every_school_has_a_real_town_a_source_and_a_school_day(self):
        towns = {row['kunta'] for row in kunnallisvero.load_data()}
        self.assertGreaterEqual(len(self.rows), 122)
        self.assertEqual(len({(r['kunta'], r['koulu']) for r in self.rows}), len(self.rows))
        for row in self.rows:
            self.assertIn(row['kunta'], towns)
            self.assertTrue(row['url'].startswith('https://'), row['koulu'])
            events = row['tanssit'] + ([row['penkkarit']] if row['penkkarit'] else [])
            self.assertTrue(events, row['koulu'])
            for event in events:
                day = date.fromisoformat(event['pvm'])
                self.assertTrue(date(2027, 2, 4) <= day <= wanhat.LAST_DAY, row['koulu'])
                self.assertLess(day.weekday(), 5, row['koulu'])
                if 'klo' in event:
                    self.assertRegex(event['klo'], r'^(?:[89]|1\d|2[01])\.[0-5]\d$')

    def test_most_schools_keep_the_days_the_first_sentence_names(self):
        bench = [r['penkkarit']['pvm'] for r in self.rows if r['penkkarit']]
        self.assertGreater(bench.count('2027-02-11'), len(bench) * .8)
        dances = [{e['pvm'] for e in r['tanssit']} for r in self.rows if r['tanssit']]
        self.assertGreater(sum('2027-02-12' in days for days in dances), len(dances) * .6)

    def test_towns_that_dance_a_week_later_are_named(self):
        every, some = wanhat._later(self.rows)
        for town in ('Joensuu', 'Kokkola', 'Naantali'):
            self.assertIn(town, every)
        for town in ('Helsinki', 'Turku', 'Tuusula'):
            self.assertIn(town, some)
        self.assertIn('Kaustinen to 4.2.', self.text)
        self.assertIn('Sonkajärvi to 25.2.', self.text)
        self.assertIn('Jyväskylä (normaalikoulu) pe 5.2.', self.text)

    def test_one_line_tells_day_clock_audience_and_place(self):
        self.assertIn('Kallion lukio: penkkarit to 11.2., tanssit pe 19.2. klo 14.00 koululle (Paasitorni); '
                      'klo 17.00 ja 18.30 vanhemmille ja ystäville (Paasitorni)', self.text)
        self.assertNotIn('None', self.text)

    def test_section_leaves_the_guide_after_the_last_day(self):
        last = datetime.combine(wanhat.LAST_DAY, datetime.min.time(), FI)
        self.assertIn(wanhat.SECTION, titles(last))
        self.assertNotIn(wanhat.SECTION, titles(last + timedelta(days=1)))


if __name__ == '__main__':
    unittest.main()
