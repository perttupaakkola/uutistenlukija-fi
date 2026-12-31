"""Spring enrolment of the adult education centres in the school dates guide: rows, clock times and the days it changes."""
import re
import unittest
from datetime import datetime, timedelta

from news_mvp import kansalaisopistot as opistot
from news_mvp import kunnallisvero
from news_mvp.guide_dates import FI
from news_mvp.hiihtoloma import guide

PATH, ORIGIN = '/oppaat/koulujen-loma-ajat-2026-2027/', 'https://uutistenlukija.fi'
NEW_YEAR = datetime(2027, 1, 1, 1, tzinfo=FI)


def titles(moment):
    return [title for title, _ in guide(PATH, ORIGIN, moment)['sections']]


def text(moment):
    return re.sub(r'<[^>]+>', '', opistot.section(moment).replace('</li>', '\n'))


class Kansalaisopistot(unittest.TestCase):
    def test_every_centre_has_real_towns_a_source_and_a_plausible_opening(self):
        value = opistot.data()
        towns = {row['kunta'] for row in kunnallisvero.load_data()}
        self.assertGreater(len(value['opistot']), 140)
        for row in value['opistot']:
            self.assertTrue(row['kunnat'], row['nimi'])
            self.assertLessEqual(set(row['kunnat']), towns, row['nimi'])
            self.assertTrue(row['url'].startswith('https://'), row['nimi'])
            for opening in row['avautuu']:
                self.assertRegex(opening['aika'], r'^2027-01-\d\dT(?:0[6-9]|1\d|2[0-3]):[0-5]\d$', row['nimi'])

    def test_the_minute_an_enrolment_opens_moves_the_centre_to_the_open_ones(self):
        ahead = opistot.coming(NEW_YEAR)
        self.assertGreaterEqual(len(ahead), 10)
        moment, row, _ = ahead[0]
        self.assertIn(f'{opistot._clock(moment)} {row["kunnat"][0]}', text(NEW_YEAR))
        self.assertNotIn(row['nimi'], [r['nimi'] for t, r, _ in opistot.coming(moment) if t == moment])
        self.assertIn('ilmoittautuminen alkaa vasta tammikuussa', text(NEW_YEAR))

    def test_after_the_last_opening_nothing_is_said_to_begin(self):
        last = max(t for t, _, _ in opistot.coming(NEW_YEAR))
        after = text(last + timedelta(minutes=1))
        self.assertNotIn('alkaa', after)
        self.assertIn('voi ilmoittautua nyt kaikissa', after)

    def test_section_stands_near_the_top_until_schools_begin_and_leaves_after_january(self):
        self.assertLess(titles(NEW_YEAR).index(opistot.SECTION), titles(NEW_YEAR).index('Hiihtoloma 2027 viikoittain'))
        end = datetime.combine(opistot.LAST_DAY, datetime.min.time(), FI)
        self.assertGreater(titles(end).index(opistot.SECTION), titles(end).index('Hiihtoloma 2027 viikoittain'))
        self.assertNotIn(opistot.SECTION, titles(end + timedelta(days=1)))
        self.assertNotIn('#kansalaisopistot', str(guide(PATH, ORIGIN, end + timedelta(days=1))['sections']))


if __name__ == '__main__':
    unittest.main()
