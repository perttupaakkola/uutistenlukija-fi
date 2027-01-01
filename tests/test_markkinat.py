"""Markets of 2027 in the Christmas market guide: rows, wording and the day each market leaves the page."""
import re
import unittest
from datetime import date, datetime, timedelta

from news_mvp import kunnallisvero, markkinat, utility_guides
from news_mvp.guide_dates import FI

PATH = '/oppaat/joulumarkkinat-2026/'


def guide(moment):
    return next(g for g in utility_guides.guides(moment) if g['path'] == PATH)


def text(moment):
    return re.sub(r'<[^>]+>', '', markkinat.section(moment).replace('<br>', ': '))


class Markkinat(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2027, 1, 2, 9, tzinfo=FI)

    def test_every_market_has_a_real_town_a_source_and_days_in_order(self):
        towns = {row['kunta'] for row in kunnallisvero.load_data()}
        rows = markkinat.rows()
        self.assertGreaterEqual(len({row['kunta'] for row in rows}), 46)
        self.assertEqual(len({(r['kunta'], r['nimi'], r['paivat'][0][0]) for r in rows}), len(rows))
        for row in rows:
            self.assertIn(row['kunta'], towns)
            self.assertTrue(row['url'].startswith('https://') and row['lahde'], row['nimi'])
            days = [(date.fromisoformat(a), date.fromisoformat(b)) for a, b in row['paivat']]
            self.assertEqual(days, sorted(days))
            for start, end in days:
                self.assertEqual((start.year, end.year), (2027, 2027))
                self.assertTrue(0 <= (end - start).days <= 10, row['nimi'])
                self.assertLessEqual(end, markkinat.LAST_DAY)
                # A weekday named with an opening time has to be a market day: catches a wrong date.
                named = {start.fromordinal(n).weekday() for n in range(start.toordinal(), end.toordinal() + 1)}
                for first, last in re.findall(r'\b(ma|ti|ke|to|pe|la|su)(?:–(ma|ti|ke|to|pe|la|su))? klo', row['klo']):
                    for name in filter(None, (first, last)):
                        self.assertIn(markkinat.WEEKDAYS.index(name), named, (row['nimi'], row['klo']))

    def test_monthly_markets_keep_the_rule_the_text_gives(self):
        series = {row['kunta']: [date.fromisoformat(a) for a, _ in row['paivat']]
                  for row in markkinat.rows() if len(row['paivat']) > 1}
        self.assertEqual(set(series), {'Helsinki', 'Hämeenlinna', 'Mikkeli', 'Pieksämäki'})
        self.assertTrue(all(d.weekday() == 6 and d.day <= 7 for d in series['Helsinki']))
        self.assertTrue(all(d.weekday() == 1 and d.day <= 7 for d in series['Hämeenlinna']))
        self.assertTrue(all(d.weekday() == 5 for d in series['Mikkeli']))
        self.assertTrue(all(d.weekday() == 0 for d in series['Pieksämäki']))

    def test_words_people_search_for(self):
        told = text(self.now)
        self.assertIn('Seuraavaksi: Mikkeli la 2.1., Helsinki su 3.1., Pieksämäki ma 11.1. ja Kuopio pe–la 29.–30.1.', told)
        self.assertIn('Markkinat helmikuussa 2027', told)
        self.assertIn('Kuopio pe–la 29.–30.1.: Tammimarkkinat, kauppatori, pe klo 9–16, la klo 9–15', told)
        self.assertIn('Joensuu to–su 29.7.–1.8.', told)
        self.assertIn('Helsinki: Hakaniemen maalaismarkkinat su 3.1., 7.2., 7.3.', told)
        self.assertNotIn('None', told)
        self.assertNotIn(', ,', told)

    def test_a_market_leaves_after_its_last_day(self):
        last = datetime(2027, 1, 30, 22, tzinfo=FI)
        self.assertIn('Kuopio pe–la 29.–30.1.', text(last))
        after = text(last + timedelta(days=1))
        self.assertNotIn('Tammimarkkinat', after)
        self.assertNotIn('tammikuussa', after)

    def test_section_leads_the_guide_from_new_year_until_the_last_market(self):
        self.assertNotIn(markkinat.TITLE, dict(guide(datetime(2026, 12, 31, 22, tzinfo=FI))['sections']))
        self.assertTrue(guide(datetime(2026, 12, 31, 22, tzinfo=FI))['title'].startswith('Joulumarkkinat 2026'))
        g = guide(self.now)
        self.assertEqual(g['title'], markkinat.PAGE_TITLE)
        page = utility_guides._event_guide_html(g, utility_guides.guide_events(g))
        self.assertTrue(page.startswith(f'<section id="{markkinat.ANCHOR}">'))
        self.assertEqual(page.count(markkinat.TITLE), 1)
        self.assertTrue(g['answer'].startswith('Seuraavat markkinat vuonna 2027: Mikkeli la 2.1.'))
        self.assertIn('oli Senaatintorilla', g['answer'])
        end = datetime.combine(markkinat.LAST_DAY, datetime.min.time(), FI)
        self.assertIn(markkinat.TITLE, dict(guide(end)['sections']))
        self.assertNotIn(markkinat.TITLE, dict(guide(end + timedelta(days=1))['sections']))


if __name__ == '__main__':
    unittest.main()
