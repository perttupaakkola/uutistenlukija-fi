"""Epiphany 6.1.2027 inside the Christmas guide: sourced rows, leading after New Year, gone once the day is over."""
from datetime import datetime
import re
import unittest
from news_mvp import joulukuusi, loppiainen as epiphany, new_year_hours, services, utility_guides

PATH = '/oppaat/joulu-2026/'


class Epiphany(unittest.TestCase):
    def guide(self, value):
        return next(g for g in utility_guides.guides(datetime.fromisoformat(value)) if g['path'] == PATH)

    def titles(self, value):
        return [title for title, _ in self.guide(value)['sections']]

    def test_every_event_has_a_source_and_a_time_or_a_note(self):
        self.assertGreaterEqual(len(epiphany.ROWS), 100)
        self.assertEqual(len({row[1:4] for row in epiphany.ROWS}), len(epiphany.ROWS))
        for group, town, _, text, sources in epiphany.ROWS:
            self.assertIn(group, ('valot', 'ulkoilu', 'tanssit', 'konsertit', 'aatto'))
            self.assertTrue(sources and all(url.startswith('http') and label for url, label in sources), town)
            self.assertRegex(text, r'klo \d|Tarkista kellonaika|viimeinen päivä', town)

    def test_hours_are_answers(self):
        for town, name, url, value in epiphany.HOURS['shops']:
            self.assertTrue(url.startswith('https://'))
            self.assertRegex(value, r'^(\d{1,2}(\.\d\d)?–\d{1,2}(\.\d\d)?|24 h|suljettu)$', (town, name))
        self.assertGreater(len(epiphany.HOURS['shops']), 300)
        self.assertTrue(all(len(row) == 4 and all(row) for row in epiphany.HOURS['centres']))

    def test_pools_and_museums_say_open_hours_or_closed(self):
        data = epiphany.LEISURE
        for town, name, url, value in data['pools'] + data['museums']:
            self.assertTrue(url.startswith('http'))
            self.assertRegex(value, r'^(\d{1,2}(\.\d\d)?–\d{1,2}(\.\d\d)?|suljettu)$', (town, name))
        closed, listed = {town for town, _ in data['closed']}, {row[0] for row in data['pools']}
        self.assertFalse(closed & listed)
        self.assertGreaterEqual(len(listed), 30)
        body = epiphany.section()
        for town in ('Lahdessa', 'Seinäjoella', 'Vaasassa'):  # the answer names closed halls
            self.assertIn(town, epiphany.answer())
        for town in ('Lahti', 'Seinäjoki', 'Vaasa'):
            self.assertIn(town, closed)
        # Both pages list an Epiphany time although the pools are shut for repairs (read 1.1.2027).
        self.assertNotIn('Myyrmäki', [row[1] for row in data['pools']])
        self.assertNotIn('Impivaara', [row[1] for row in data['pools']])
        self.assertIn('Impivaaran altaat ovat poissa käytöstä', body)
        self.assertIn('<div lang="en">', body)
        self.assertLess(body.index('id="loppiainen-uimahallit"'), body.index('id="loppiainen-kaupat"'))

    def test_buses_and_both_grocery_chains_are_answered(self):
        body = epiphany.section()
        self.assertIn(f'{epiphany.BUSES}</h3>', body)
        # Read 31.12.2026: Seinajoki lists 6.1. among the days without city buses; everyone else runs a Sunday.
        for city in ('Seinäjoki', 'Salo', 'Kajaani'):
            self.assertIn(city, body.split('Ei paikallisbusseja 6.1.')[1].split('</li>')[0])
        for city, url in epiphany.SUNDAY:
            self.assertIn(f'href="{url}"', body, city)
        lidl = sum(row[1].startswith('Lidl') for row in epiphany.HOURS['shops'])
        self.assertGreater(lidl, 150)
        self.assertIn(f'{lidl} myymälää', body)
        self.assertIn(f"{len(epiphany.HOURS['shops']) - lidl} Prismaa", body)

    def test_place_in_the_guide_follows_the_calendar(self):
        self.assertNotIn(epiphany.TITLE, self.titles('2026-12-26T23:30:00+02:00'))
        self.assertEqual(self.titles('2026-12-27T08:00:00+02:00')[3], new_year_hours.TITLE)
        self.assertEqual(self.titles('2026-12-27T08:00:00+02:00')[4], epiphany.TITLE)
        self.assertEqual(self.titles('2027-01-02T08:00:00+02:00')[:2], [epiphany.TITLE, joulukuusi.SECTION])
        self.assertNotIn(epiphany.TITLE, self.titles('2027-01-07T00:30:00+02:00'))
        self.assertIn('valoajelu', self.guide('2027-01-03T08:00:00+02:00')['answer'])
        self.assertNotIn('valoajelu', self.guide('2027-01-07T00:30:00+02:00')['answer'])

    def test_the_page_is_named_after_the_list_it_opens_with(self):
        for value, named in (('2027-01-01T22:00:00+02:00', False), ('2027-01-02T04:00:00+02:00', True),
                             ('2027-01-06T20:00:00+02:00', True), ('2027-01-07T08:00:00+02:00', False)):
            guide = self.guide(value)
            self.assertEqual(guide['title'].startswith('Loppiainen 6.1.2027'), named, value)
            self.assertEqual(guide['sections'][0][0] == epiphany.TITLE, named, value)

    def test_a_phone_reader_meets_the_answer_and_the_town_picker_first(self):
        page = utility_guides.render_guide(self.guide('2027-01-03T12:00:00+02:00'), lambda _t, body, *_a, **_k: body, False)
        lead, contents = page.index('<p class="lead">'), page.index('class="guide-contents"')
        picker, first = page.index('id="guide-picker"'), page.index(epiphany._item(epiphany.ROWS[0]))
        self.assertLess(lead, contents)
        self.assertLess(contents, picker)
        self.assertLess(picker, first)
        self.assertIn('<details><summary>Oppaan sisältö</summary>', page)
        self.assertNotIn('Joulupyhät päättyivät', page)  # a coming day is not introduced by a passed one
        for town in epiphany.towns():
            self.assertIn(f'<option value="{utility_guides._anchor(town)}">{town}</option>', page)
        for value in ('2026-12-24T09:00:00+02:00', '2027-01-01T09:00:00+02:00', '2027-01-03T12:00:00+02:00',
                      '2027-01-08T12:00:00+02:00'):
            page = utility_guides.render_guide(self.guide(value), lambda _t, body, *_a, **_k: body, False)
            self.assertNotIn('<p> ·', page, value)
            self.assertNotIn('<p></p>', page, value)
            self.assertLessEqual(page.count('id="guide-picker"'), 1, value)
        self.assertIn('Joulupyhät päättyivät', page)

    def test_every_row_is_on_the_page_once_and_links_work(self):
        for value in ('2026-12-27T08:00:00+02:00', '2027-01-04T08:00:00+02:00'):
            page = utility_guides.render_guide(self.guide(value), lambda _t, body, *_a, **_k: body, False)
            self.assertIn(f'<section id="{epiphany.ANCHOR}">', page)
            for row in epiphany.ROWS:
                self.assertEqual(page.count(epiphany._item(row)), 1, row[1:3])
            ids = re.findall(r' id="([^"]+)"', page)
            self.assertEqual(len(set(ids)), len(ids))
            for target in re.findall(r'href="#([^"]+)"', page):
                self.assertIn(target, ids)

    def test_entrance_from_2_january_until_the_evening_of_the_day(self):
        def entry(value):
            return services.catalogue(datetime.fromisoformat(value), [self.guide(value)], {})[PATH]
        self.assertIn('Loppiaistulet', entry('2027-01-02T08:00:00+02:00').summary)
        value = '2027-01-06T12:00:00+02:00'
        page = utility_guides.render_guide(self.guide(value), lambda _t, body, *_a, **_k: body, False)
        self.assertIn('Aura', entry(value).places)
        for town in entry(value).places:
            self.assertIn(f'<li id="{utility_guides._anchor(town)}">', page)
        self.assertFalse(entry('2027-01-06T23:30:00+02:00').current)


if __name__ == '__main__':
    unittest.main()
