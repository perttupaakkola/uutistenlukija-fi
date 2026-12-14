"""The three operator drafts lead to dated, directly readable local answers."""
import re
import unittest
from datetime import datetime
from pathlib import Path

from news_mvp import junavahti, kunnallisvero, site, utility_guides


def train_day(delays, day='2026-12-13'):
    trains = []

    def add(start, end, delay):
        trains.append(dict(trainCategory='Commuter', trainType='HL', trainNumber=len(trains),
                           departureDate=day, cancelled=delay == 'cancelled', timeTableRows=[
                               dict(stationShortCode=start, type='DEPARTURE'),
                               dict(stationShortCode=end, type='ARRIVAL',
                                    actualTime=day + 'T09:00:00Z' if delay is not None else None,
                                    differenceInMinutes=delay)]))

    for delay in delays:
        add('HKI', 'KE', delay)
    # Eight worse directions, including the reverse, occupy the comparison table.
    for origin in ('KE', 'A', 'B', 'C', 'D', 'E', 'F', 'G'):
        for _ in range(5):
            add(origin, 'HKI', 10)
    return junavahti.compute(trains, [], day)


class LocalLinks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        edition = utility_guides.guides(datetime.fromisoformat('2026-12-14T08:00:00Z'))
        cls.pages = {g['path']: utility_guides.render_guide(g, site.page, True)
                     for g in edition if g['path'] in ('/oppaat/joulu-2026/', '/oppaat/kunnallisvero-2027/')}
        cls.day = train_day([4, 5, 0, 0, 15, None, 'cancelled'])
        cls.pages[junavahti.PATH] = junavahti.render(cls.day, {}, site.page)

    def section(self, path, fragment):
        page = self.pages[path]
        self.assertEqual(page.count(f' id="{fragment}"'), 1)
        self.assertIn(f'href="#{fragment}"', page)
        self.assertIn(f'rel="canonical" href="{utility_guides.ORIGIN}{path}"', page)
        return page.split(f'<section id="{fragment}">', 1)[1].split('</section>', 1)[0]

    def test_three_plain_bookmarks_match_the_internal_drafts(self):
        drafts = (Path(__file__).resolve().parents[1] / 'ops/local-placements.md').read_text()
        targets = re.findall(r'\(https://uutistenlukija\.fi(/[^?#]+/)#([a-z0-9-]+)\)', drafts)
        self.assertCountEqual([path for path, _ in targets], self.pages.keys())
        for path, fragment in targets:
            answer = self.section(path, fragment)
            self.assertIn(f'href="{utility_guides.ORIGIN}{path}#{fragment}"', answer)
            self.assertIn('href="/rss.xml"', answer)
            self.assertIn('Kun jaat linkin', answer)
            self.assertNotRegex(answer, r'<(?:script|form|details)\b|utm_|style=')

    def test_tax_and_hours_keep_their_sources_and_dates(self):
        tax = self.section('/oppaat/kunnallisvero-2027/', 'kunta-284')
        for value in ('Koski Tl', '7,4 % vuonna 2026', '8,6 % vuonna 2027', '+1,2 prosenttiyksikköä',
                      '9.12.2026', kunnallisvero.KUNTALIITTO_SOURCE, kunnallisvero.FINLEX_SOURCE):
            self.assertIn(value, tax)
        hours = self.section('/oppaat/joulu-2026/', 'vaasa')
        self.assertIn('https://www.rewell.fi/aukioloajat/', hours)
        self.assertIn('Rewell on joulupäivänä 25.12.2026 suljettu', utility_guides._plain(hours))
        self.assertIn('Rewell 8–15 suljettu 10–21', utility_guides._plain(hours))

    def test_direction_is_stable_outside_the_ranking_and_excludes_observation_gaps(self):
        self.assertFalse(any(row['destination_code'] == 'KE' for row in self.day['routes']))
        answer = self.section('/junavahti/', 'reitti-hki-ke')
        for value in ('Helsinki → Kerava', '13.12.2026', '5 junan saapuminen', '3 (60,0 %)',
                      'alle 5 minuuttia', 'havaintoja oli 1', 'peruttuja junia 1', junavahti.SOURCE):
            self.assertIn(value, answer)

    def test_partial_cancellation_is_explained_without_double_counting(self):
        result = train_day([4, 5, 0, 0, 15, None])
        route = next(row for row in result['route_totals'] if row['destination_code'] == 'KE')
        route['partly_cancelled'] = 1
        answer = junavahti._kerava(result)
        self.assertIn('pääteasema Kerava', answer)
        self.assertIn('Osittain peruttuja vuoroja oli 1', answer)
        self.assertIn('3 (60,0 %)', answer)

    def test_sparse_missing_and_legacy_days_keep_the_target_without_a_percentage(self):
        legacy = dict(self.day, method=junavahti.LEGACY_METHOD)
        for result, expected in ((train_day([0] * 4, '2026-12-12'), '12.12.2026'),
                                 (train_day([None, 'cancelled']), 'ei saatu saapumishavaintoja'),
                                 (train_day([]), 'ei ole vertailukelpoisia'),
                                 (legacy, 'ei ole vertailukelpoisia')):
            answer = junavahti._kerava(result)
            self.assertIn('id="reitti-hki-ke"', answer)
            self.assertIn(expected, answer)
            self.assertNotIn('%', answer)
