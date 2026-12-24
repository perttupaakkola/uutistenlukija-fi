"""The English opening hours stay equal to the Finnish tables and leave after New Year's Day."""
from datetime import datetime
import re
import unittest
from news_mvp import christmas_english as english, utility_guides


class EnglishHours(unittest.TestCase):
    def guide(self, value):
        now = datetime.fromisoformat(value)
        return next(g for g in utility_guides.guides(now) if g['path'] == utility_guides.GUIDE_PATHS[21])

    def test_shown_near_the_top_only_during_the_holidays(self):
        titles = lambda value: [title for title, _ in self.guide(value)['sections']]
        self.assertNotIn(english.TITLE, titles('2026-12-24T23:59:00+02:00'))
        self.assertEqual(titles('2026-12-25T01:00:00+02:00').index(english.TITLE), 1)
        self.assertEqual(titles('2026-12-31T12:00:00+02:00').index(english.TITLE), 1)
        self.assertNotIn(english.TITLE, titles('2027-01-02T00:00:00+02:00'))
        rendered = utility_guides.render_guide(self.guide('2026-12-25T09:00:00+02:00'), lambda _t, body, *_a, **_k: body, False)
        self.assertEqual(rendered.count(f'<section id="{english.ANCHOR}" lang="en">'), 1)
        self.assertLess(rendered.index(f'id="{english.ANCHOR}"'), rendered.index('id="aukioloajat"'))

    def test_hours_match_the_finnish_tables(self):
        finnish = dict(self.guide('2026-12-25T09:00:00+02:00')['sections'])[utility_guides.STORE_HOURS_TITLE]
        for place, shop, url, christmas, boxing, eve, new_year in english.ROWS:
            if url == english.HOK:
                for name in re.findall(r'Prisma (\w+)', shop):
                    self.assertRegex(finnish, name + r'[^.;<]* palvelevat ympäri vuorokauden')
                continue
            row = re.search(r'href="' + re.escape(url) + r'".*?</tr>', finnish, re.S)[0]
            self.assertEqual(re.findall(r'<td>(.*?)</td>', row)[1:], [christmas, boxing], shop)


if __name__ == '__main__':
    unittest.main()
