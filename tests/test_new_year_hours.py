"""New Year opening hours: every row is an answer, and the full tables replace the expired Christmas ones."""
from datetime import datetime
import re
import unittest
from news_mvp import christmas_english, new_year_hours as hours, services, utility_guides


class NewYearHours(unittest.TestCase):
    def guide(self, value):
        now = datetime.fromisoformat(value)
        return next(g for g in utility_guides.guides(now) if g['path'] == utility_guides.GUIDE_PATHS[21])

    def rendered(self, value):
        return utility_guides.render_guide(self.guide(value), lambda _t, body, *_a, **_k: body, False)

    def test_rows_are_clean(self):
        shops, centres = hours.data()['shops'], hours.data()['centres']
        self.assertGreater(len(shops), 950)
        self.assertEqual(len({(row[0], row[1]) for row in shops}), len(shops))
        for row in shops:
            self.assertTrue(row[2].startswith('https://'))
            for value in row[3:]:
                self.assertRegex(value, r'^(\d{1,2}(\.\d\d)?–\d{1,2}(\.\d\d)?|24 h|suljettu|ei tietoa)$', row)
            self.assertNotEqual(row[3:], ['ei tietoa', 'ei tietoa'])
        self.assertTrue(all(row[3] and row[4] for row in centres))
        # Not marked by the shop itself on 24.12.: its page showed the ordinary Friday.
        self.assertNotIn('Sale Ruka', [row[1] for row in shops])

    def test_summary_first_then_full_tables_in_place_of_the_christmas_ones(self):
        self.assertNotIn(hours.TITLE, dict(self.guide('2026-12-24T23:59:00+02:00')['sections']))
        before, after = self.rendered('2026-12-25T09:00:00+02:00'), self.rendered('2026-12-27T00:30:00+02:00')
        self.assertIn(f'<section id="{hours.ANCHOR}">', before)
        self.assertLess(before.index(f'id="{hours.ANCHOR}"'), before.index('id="aukioloajat"'))
        self.assertIn(utility_guides.STORE_HOURS_TITLE, before)
        self.assertNotIn(utility_guides.STORE_HOURS_TITLE, after)
        self.assertEqual(self.guide('2026-12-27T00:30:00+02:00')['sections'][0][0], hours.TITLE)
        for page in (before, after):
            ids = re.findall(r' id="([^"]+)"', page)
            self.assertEqual(len(set(ids)), len(ids))
            for target in re.findall(r'href="#([^"]+)"', page):
                self.assertIn(target, ids)
        self.assertEqual(after.count('<section id="rovaniemi">'), 1)
        self.assertIn('>Prisma Rovaniemi</a></th><td>8–21</td><td>10–21</td>', after)

    def test_guide_and_its_entrances_speak_of_new_year_from_27_to_1(self):
        entry = lambda value: services.catalogue(datetime.fromisoformat(value), [self.guide(value)], {})['/oppaat/joulu-2026/']
        self.assertIn('24.–26.12.', entry('2026-12-26T12:00:00+02:00').summary)
        self.assertNotIn('Uudenvuodenaattona', self.guide('2026-12-26T12:00:00+02:00')['answer'])
        for value in ('2026-12-27T00:05:00+02:00', '2027-01-01T22:00:00+02:00'):
            self.assertTrue(entry(value).current)
            self.assertIn('1.1.2027', entry(value).summary)
            self.assertIn('Uudenvuodenpäivänä perjantaina 1.1.2027', self.guide(value)['answer'])
            page = self.rendered(value)
            for town in entry(value).places:
                self.assertIn(f'id="{utility_guides._anchor(town)}"', page)
        self.assertNotIn('31.12.', self.guide('2027-01-01T09:00:00+02:00')['answer'])
        after = '2027-01-01T23:05:00+02:00'
        self.assertFalse(entry(after).current)
        self.assertNotIn(hours.TITLE, dict(self.guide(after)['sections']))
        self.assertNotIn(utility_guides.STORE_HOURS_TITLE, dict(self.guide(after)['sections']))
        self.assertNotIn('Uudenvuodenaattona torstaina', self.guide(after)['answer'])

    def test_english_hours_agree(self):
        listed = {row[2]: row[3:] for row in hours.data()['shops']}
        for _, shop, url, _, _, eve, day in christmas_english.ROWS:
            if url != christmas_english.HOK and day is not None:
                self.assertEqual(listed[url], [eve, day], shop)
            elif day is None:
                self.assertNotIn(url, listed)


if __name__ == '__main__':
    unittest.main()
