"""Municipal baby bonus table in the Kela payment-date guide."""
from datetime import datetime
import html
import re
import unittest
from urllib.parse import urlsplit

from news_mvp import utility_guides, vauvaraha

NEWSROOMS = ('yle.fi', 'hs.fi', 'is.fi', 'iltalehti.fi', 'mtvuutiset.fi', 'como.fi', 'nyt24.fi')
PATH = '/oppaat/kelan-maksupaivat-2026-2027/'


class BabyBonus(unittest.TestCase):
    def setUp(self):
        self.data = vauvaraha.data()
        self.rows = {r['kunta']: r for r in self.data['kunnat']}
        self.text = vauvaraha.section()

    def test_each_town_once_from_its_own_source(self):
        self.assertEqual(len(self.rows), len(self.data['kunnat']))
        self.assertFalse(set(self.rows) & {r['kunta'] for r in self.data['loppuu']})
        for row in self.data['kunnat'] + self.data['loppuu']:
            host = urlsplit(row['lahde']).hostname
            self.assertFalse(any(host == n or host.endswith('.' + n) for n in NEWSROOMS), row['kunta'])
            self.assertIn(html.escape(row['lahde']), self.text)
            self.assertTrue(re.compile(row['todiste']))

    def test_total_matches_the_yearly_payment(self):
        checked = 0
        for row in self.rows.values():
            m = re.match(r'([\d ]+) € vuodessa (\w+) vuoden ajan', row['miten'].replace('\xa0', ' '))
            if not m:
                continue
            years = {'kolmen': 3, 'neljän': 4, 'viiden': 5, 'kuuden': 6, 'kahdeksan': 8, 'kymmenen': 10}[m[2]]
            self.assertEqual(int(m[1].replace(' ', '')) * years, row['vertailu'], row['kunta'])
            checked += 1
        self.assertGreaterEqual(checked, 9)

    def test_named_largest_sums_match_the_table(self):
        top = sorted(self.rows.values(), key=lambda r: -r['vertailu'])
        self.assertEqual(top[0]['kunta'], 'Luhanka')
        self.assertEqual({r['kunta'] for r in top if r['vertailu'] == 6000}, {'Tervola', 'Vesanto'})
        self.assertEqual({r['kunta'] for r in top if r['vertailu'] == 5000}, {'Miehikkälä', 'Simo', 'Vimpeli'})

    def test_section_follows_child_benefit_and_january_turns_to_past(self):
        def guide(day):
            now = datetime.fromisoformat(day + 'T10:00:00+02:00')
            return next(g for g in utility_guides.guides(now) if g['path'] == PATH)
        names = [t for t, _ in guide('2026-12-29')['sections']]
        self.assertEqual(names.index(vauvaraha.SECTION), names.index('Lapsilisän maksupäivät 2026 ja 2027') + 1)
        self.assertIn('raha haetaan heti', dict(guide('2027-01-31')['sections'])[vauvaraha.SECTION])
        self.assertIn('raha haettiin heti', dict(guide('2027-02-01')['sections'])[vauvaraha.SECTION])


if __name__ == '__main__':
    unittest.main()
