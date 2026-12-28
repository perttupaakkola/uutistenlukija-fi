"""Health-centre fees by wellbeing services county in the pensions guide."""
from datetime import datetime
import html
import re
import unittest
from urllib.parse import urlsplit

from news_mvp import terveysmaksut, utility_guides

NEWSROOMS = ('yle.fi', 'hs.fi', 'is.fi', 'iltalehti.fi', 'mtvuutiset.fi', 'aamulehti.fi')


class HealthCentreFees(unittest.TestCase):
    def setUp(self):
        self.rows = terveysmaksut.areas()
        self.text = terveysmaksut.section()

    def test_every_county_once_with_its_own_source(self):
        names = [r['alue'] for r in self.rows]
        self.assertEqual(len(names), 22)  # 21 counties and Helsinki
        self.assertEqual(len(set(names)), 22)
        for row in self.rows:
            host = urlsplit(row['lahde']).hostname
            self.assertFalse(any(host == n or host.endswith('.' + n) for n in NEWSROOMS), row['alue'])
            self.assertIn(html.escape(row['lahde']), self.text)

    def test_no_price_is_above_the_legal_maximum_and_a_missing_one_is_said(self):
        value = lambda p: float(p.replace(',', '.'))
        for row in self.rows:
            self.assertLessEqual(value(row['tammi']), value(terveysmaksut.JANUARY_MAX), row['alue'])
            if row['maalis'] is None:
                self.assertTrue(row['huom'], row['alue'])
            else:
                self.assertLessEqual(value(row['maalis']), value(terveysmaksut.MARCH_MAX), row['alue'])

    def test_named_lower_prices_match_the_table(self):
        march = {r['alue']: r['maalis'] for r in self.rows}
        self.assertEqual([march[a] for a in ('Helsinki', 'Vantaa ja Kerava', 'Pirkanmaa', 'Kanta-Häme', 'Länsi-Uusimaa')],
                         ['0', '28,00', '31,00', '31,00', '33,20'])
        lower = {a for a, p in march.items() if p not in (None, terveysmaksut.MARCH_MAX)}
        self.assertEqual(lower, {'Helsinki', 'Vantaa ja Kerava', 'Pirkanmaa', 'Kanta-Häme', 'Länsi-Uusimaa'})

    def test_section_stands_second_and_turns_to_past_tense_in_march(self):
        def body(day):
            now = datetime.fromisoformat(day + 'T10:00:00+02:00')
            guide = next(g for g in utility_guides.guides(now) if g['path'] == '/oppaat/elakkeet-2027/')
            self.assertEqual([t for t, _ in guide['sections']].index(terveysmaksut.SECTION), 1)
            return re.sub(r'<[^>]+>', '', dict(guide['sections'])[terveysmaksut.SECTION])
        self.assertIn('on määrä nousta 1.3.2027', body('2027-02-28'))
        self.assertIn('enimmäishinta nousi 1.3.2027', body('2027-03-01'))
        self.assertNotIn('on määrä nousta', body('2027-03-01'))


if __name__ == '__main__':
    unittest.main()
