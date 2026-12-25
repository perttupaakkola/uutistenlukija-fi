"""Regression tests for the three upgraded holiday-week and winter 2026–2027 guides."""
import csv
import io
import json
import re
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

from guide_helpers import render_at

from news_mvp import calendar_feed, guide_evidence, services, site, utility_guides
from tests.test_no_disclaimers import BANNED as DISCLAIMER_BANNED

KELA_PATH = '/oppaat/kelan-maksupaivat-2026-2027/'
JOULU_PATH = '/oppaat/joulu-2026/'
SKI_PATH = '/oppaat/laskettelukausi-2026-2027/'
NOW = datetime.fromisoformat('2026-12-18T12:00:00+02:00')


class EmptyStore:
    def articles(self):
        return []

    def mark_rendered(self, ids):
        pass


class HolidayWeekGuides(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.guide_list = utility_guides.guides(NOW)
        cls.guides = {g['path']: g for g in cls.guide_list}
        cls.events = {g['path']: utility_guides.guide_events(g) for g in cls.guide_list}
        cls.tempdir = tempfile.TemporaryDirectory(prefix='holiday-week-guides-')
        cls.addClassCleanup(cls.tempdir.cleanup)
        cls.output = Path(cls.tempdir.name)
        render_at(EmptyStore(), cls.output, NOW, public=True)
        cls.pages = {
            path: (cls.output / path.strip('/') / 'index.html').read_text(encoding='utf-8')
            for path in (KELA_PATH, JOULU_PATH, SKI_PATH)
        }

    def test_no_new_guide_urls_added(self):
        self.assertEqual(len(set(utility_guides.GUIDE_PATHS)), len(utility_guides.GUIDE_PATHS))
        for path in (KELA_PATH, JOULU_PATH, SKI_PATH):
            self.assertIn(path, utility_guides.GUIDE_PATHS)

    def test_kela_guide_leads_with_dec_2026_jan_2027_csv_and_dataset_schema(self):
        guide = self.guides[KELA_PATH]
        rendered = self.pages[KELA_PATH]

        self.assertNotIn('Lokakuun ja marraskuun 2026 seuraavat', guide['answer'])
        self.assertNotIn('Lokakuun ja marraskuun 2026 seuraavat', rendered)
        self.assertRegex(guide['updated'], r'^\d{4}-\d{2}-\d{2}$')
        self.assertIn(f'<time datetime="{guide["updated"]}">', rendered)

        for phrase in (
            '22.12.', '23.12.', '4.1.2027', '7.1.', '8.1.', '22.1.', '26.1.',
            '1 013,39 €/kk', '804,93 €/kk', '718,63 €/kk', '591,56 €/kk',
            '94,88 €/kk', 'opintoraha', 'kotihoidon tuki',
            'href="/oppaat/elakkeet-2027/"', 'href="/oppaat/verokortti-2027/"',
            'href="/kalenteri/kelan-maksupaivat-2027.ics"',
            f'href="{KELA_PATH}{utility_guides.KELA_CSV_NAME}"',
            'https://www.kela.fi/maksupaivat',
        ):
            self.assertIn(phrase, rendered)

        # CSV export exists and matches calendar_feed.KELA_EVENTS 1-to-1 (72 rows).
        csv_path = self.output / KELA_PATH.strip('/') / utility_guides.KELA_CSV_NAME
        self.assertTrue(csv_path.is_file())
        raw_csv = csv_path.read_text(encoding='utf-8')
        self.assertEqual(raw_csv.splitlines()[0], 'paivamaara;viikonpaiva;etuus;kuukausi;lahde')
        rows = list(csv.DictReader(io.StringIO(raw_csv), delimiter=';'))
        self.assertTrue(rows)
        self.assertEqual(len(rows), len(calendar_feed.KELA_EVENTS))
        for row, (day, label, _guide_path) in zip(rows, calendar_feed.KELA_EVENTS):
            self.assertEqual(row['paivamaara'], day.isoformat())
            self.assertEqual(row['viikonpaiva'], utility_guides._FINNISH_WEEKDAYS[day.weekday()])
            self.assertEqual(row['etuus'], label)
            self.assertEqual(row['kuukausi'], f'{day:%Y-%m}')
            self.assertEqual(row['lahde'], utility_guides.KELA_PAY_SOURCE)

        # Verify Jan 2027 rows specifically match the lead dates.
        jan_dates = [r['paivamaara'] for r in rows if r['kuukausi'] == '2027-01']
        self.assertEqual(
            jan_dates,
            ['2027-01-04', '2027-01-04', '2027-01-07', '2027-01-08', '2027-01-22', '2027-01-26'],
        )

        # Article and Dataset JSON-LD match updated date and CSV URL.
        schemas = {
            s['@type']: s
            for s in map(json.loads, re.findall(
                r'<script type="application/ld\+json">(.*?)</script>', rendered
            ))
        }
        for kind in ('WebPage', 'Article', 'Dataset'):
            self.assertIn(kind, schemas)
            self.assertEqual(schemas[kind]['dateModified'], guide['updated'])
        dataset = schemas['Dataset']
        self.assertEqual(dataset['creator']['name'], 'Kela')
        self.assertEqual(
            dataset['distribution']['contentUrl'],
            utility_guides.ORIGIN + KELA_PATH + utility_guides.KELA_CSV_NAME,
        )
        self.assertNotIn('NewsArticle', rendered)
        self.assertNotIn('datePublished', rendered)

    def test_joulu_guide_has_valipaivat_sections_without_breaking_tables_or_windows(self):
        guide = self.guides[JOULU_PATH]
        rendered = self.pages[JOULU_PATH]
        body = rendered.split('<article class="story', 1)[1].split('</article>', 1)[0]

        self.assertGreaterEqual(guide['updated'], '2026-12-19')
        year, month, day = guide['updated'].split('-')
        self.assertIn(f'<time datetime="{guide["updated"]}">{int(day)}.{int(month)}.{year}</time>', rendered)
        peace = dict(guide['sections'])['Joulurauhan julistukset 2026 kaupungeittain']
        self.assertIn('poikkeuksellisesti klo 14', peace)
        self.assertIn('<section id="joulurauha"><h2>Joulurauhan julistukset 2026 kaupungeittain</h2>', rendered)
        self.assertLess(rendered.index('href="#joulurauha"'), rendered.index('id="joulurauha"'))
        self.assertIn('https://www.pori.fi/uutinen/joulurauha-julistetaan-porissa-jouluaattona-raatihuoneella-4/18/12/2026/', peace)
        self.assertLess(body.index('id="aukioloajat"'), body.index('<h2>Koulujen joululoma 2026'))
        zone = utility_guides.ZoneInfo('Europe/Helsinki')
        for moment, first in ((utility_guides.datetime(2026, 12, 24, 9, tzinfo=zone), utility_guides.PEACE_TITLE),
                              (utility_guides.datetime(2026, 12, 24, 17, tzinfo=zone), utility_guides.boxing_day.TITLE),
                              (utility_guides.datetime(2026, 12, 27, 9, tzinfo=zone), utility_guides.new_year_hours.TITLE)):
            dated = {g['path']: g for g in utility_guides.guides(moment)}[JOULU_PATH]
            self.assertEqual(dated['sections'][0][0], first)
            # The New Year tables replace the expired Christmas ones; nothing else may disappear.
            names = {title for title, _ in dated['sections']}
            replaced = {utility_guides.STORE_HOURS_TITLE} if first == utility_guides.new_year_hours.TITLE else set()
            self.assertEqual({title for title, _ in guide['sections']} - names - {
                utility_guides.christmas_english.TITLE, utility_guides.new_year_hours.TITLE}, replaced)
        boxing = utility_guides.boxing_day
        self.assertLess(rendered.index('href="#tapaninpaiva"'), rendered.index('id="tapaninpaiva"'))
        listed = dict(guide['sections'])[boxing.TITLE]
        self.assertEqual(listed.count('<li>'), len(boxing.ROWS))
        self.assertEqual(len({row[1:3] for row in boxing.ROWS}), len(boxing.ROWS))
        self.assertTrue(all(row[4] and all(url.startswith('http') for url, _ in row[4]) for row in boxing.ROWS))

        sections = dict(guide['sections'])
        section_title = 'Välipäivät, uusivuosi ja loppiainen (27.12.–6.1.): apteekit, pankit, liikenne ja alennusmyynnit'
        self.assertIn(section_title, sections)
        section_html = sections[section_title]
        self.assertNotIn('<table', section_html.lower())

        for needle in (
            'https://www.apteekki.fi/apteekkihaku.html',
            'https://116117.fi/',
            '112',
            'ma 4.1.2027',
            'uudenvuodenaatto to 31.12. on normaali pankkipäivä',
            'https://www.posti.fi/ajankohtaista-postilla/postin-aukioloajat-jouluna-ja-loppuvuoden-pyhina-2026',
            'https://www.nysse.fi/ajankohtaista/liikennekalenteri.html',
            'https://www.foli.fi/fi/uutiset/joulu-ja-vuodenvaihde-f%C3%B6lin-liikenteess%C3%A4-20262027',
            'https://www.kkv.fi/kuluttaja-asiat/markkinointi-alennukset-ja-hinnan-ilmoittaminen/alennusmyynnit/',
            '30 päivältä',
            '14 päivän peruuttamisoikeus',
            '21.–31.12.2026 ja 6.1.2027',
            'href="/oppaat/uudenvuoden-ilotulitukset-2026/"',
        ):
            self.assertIn(needle, section_html)

        # Must NEVER cite the outdated 2024–2025 OSL holiday page.
        self.assertNotIn('juhlapyhien-ja-joululoman-aikaiset-poikkeukset-liikennoinnissa', rendered)
        self.assertNotIn('23.12.2024', rendered)

        # All tables on /oppaat/joulu-2026/ keep the exact 24.–26.12. contract.
        tables = re.findall(r'<table>.*?</table>', body)
        self.assertTrue(tables)
        for table in tables:
            self.assertEqual(
                re.findall(r'<th scope="col">(.*?)</th>', table)[1:],
                ['24.12.', '25.12.', '26.12.'],
            )

        # The Christmas window ends 2026-12-27; from then the same guide is offered for its New Year hours only.
        self.assertEqual(services.WINDOWS[JOULU_PATH].end, '2026-12-27')
        cat_nye = services.catalogue(
            datetime.fromisoformat('2026-12-31T12:00:00+02:00'), self.guide_list, self.events
        )
        self.assertEqual(cat_nye[JOULU_PATH].name, 'Kauppojen aukioloajat uutenavuotena')
        self.assertNotIn('24.–26.12.', cat_nye[JOULU_PATH].summary)

    def test_ski_guide_winter_upgrade_and_service_window(self):
        guide = self.guides[SKI_PATH]
        rendered = self.pages[SKI_PATH]

        self.assertEqual(guide['updated'], '2026-12-18')
        self.assertIn('<time datetime="2026-12-18">18.12.2026</time>', rendered)

        # No stale October future-tense lead.
        for stale in (
            'Seuraavaksi avaavat Tahko',
            'Vuokatin avaustavoite on pe 4.12.',
            'missä voi hiihtää jo nyt?',
        ):
            self.assertNotIn(stale, rendered)

        # Official winter real-time services & ski holiday weeks linked.
        for needle in (
            'Lumitilanne, säävaroitukset ja talviajokeli ennen lähtöä',
            'https://www.ilmatieteenlaitos.fi/talvitilanne',
            'https://www.ilmatieteenlaitos.fi/varoitukset',
            'https://liikennetilanne.fintraffic.fi/',
            'https://ski.fi/hiihtokeskukset/',
            'href="/junavahti/"',
            'href="/oppaat/koulujen-loma-ajat-2026-2027/"',
            'href="/oppaat/talvirenkaat-2026/"',
            '22.–26.2.2027',
            '1.–5.3.2027',
            '8.–12.3.2027',
        ):
            self.assertIn(needle, rendered)

        # Service window activates from 2026-12-20 and stays inactive on 2026-12-14.
        self.assertIn(SKI_PATH, services.WINDOWS)
        win = services.WINDOWS[SKI_PATH]
        self.assertEqual((win.topic, win.start, win.end, win.priority),
                         ('ski-season', '2026-12-20', '2027-03-16', 115))
        for stamp, expected in (
            ('2026-12-14T12:00:00+02:00', False),
            ('2026-12-19T23:59:00+02:00', False),
            ('2026-12-20T00:00:00+02:00', True),
            ('2027-02-22T12:00:00+02:00', True),
            ('2027-03-16T00:00:00+02:00', False),
        ):
            cat = services.catalogue(datetime.fromisoformat(stamp), self.guide_list, self.events)
            self.assertEqual(cat[SKI_PATH].current, expected, stamp)

    def test_evidence_no_disclaimers_and_plain_white_light_surfaces(self):
        for path in (KELA_PATH, JOULU_PATH, SKI_PATH):
            with self.subTest(path=path):
                guide = self.guides[path]
                rendered = self.pages[path]
                guide_evidence.validate_guide(guide)
                for banned in DISCLAIMER_BANNED:
                    self.assertNotIn(banned, rendered)
                # No inline tinted backgrounds introduced inside guide articles.
                article = rendered.split('<article class="story', 1)[1].split('</article>', 1)[0]
                self.assertNotIn('style=', article)
                for title, fragment in guide['sections']:
                    self.assertNotIn('\\', fragment, title)
                    self.assertEqual(fragment.count('<li'), fragment.count('</li>'), title)
                    self.assertEqual(len(re.findall(r'<a\b', fragment)), fragment.count('</a>'), title)


if __name__ == '__main__':
    unittest.main()
