"""Verification tests for /oppaat/koulujen-loma-ajat-2026-2027/ and /oppaat/elakkeet-2027/."""
import csv
import html
import io
import json
import re
import tempfile
import unittest
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from urllib.parse import urlsplit

from guide_helpers import render_at

from news_mvp import (
    continuations,
    guide_evidence,
    hiihtoloma,
    kansalaisopistot,
    kunnallisvero,
    llms_exports,
    services,
    site,
    source_policy,
    utility_guides,
)
from tests import test_no_disclaimers

HIIHTOLOMA_PATH = '/oppaat/koulujen-loma-ajat-2026-2027/'
ELAKKEET_PATH = '/oppaat/elakkeet-2027/'
NOW = datetime.fromisoformat('2026-12-17T10:00:00+02:00')


class EmptyStore:
    def articles(self):
        return []

    def mark_rendered(self, ids):
        pass


class HiihtolomaAndPensionsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.hiihto_rows = hiihtoloma.load_data()
        cls.tax_rows = kunnallisvero.load_data()
        cls.guides = {g['path']: g for g in utility_guides.guides(NOW)}
        cls.hiihto_guide = cls.guides[HIIHTOLOMA_PATH]
        cls.pension_guide = cls.guides[ELAKKEET_PATH]
        cls.directory = tempfile.TemporaryDirectory(prefix='neon-e-test-')
        cls.addClassCleanup(cls.directory.cleanup)
        cls.output = Path(cls.directory.name)
        render_at(EmptyStore(), cls.output, NOW, public=True)
        cls.hiihto_html = (cls.output / HIIHTOLOMA_PATH.strip('/') / 'index.html').read_text(encoding='utf-8')
        cls.pension_html = (cls.output / ELAKKEET_PATH.strip('/') / 'index.html').read_text(encoding='utf-8')

    def test_hiihtoloma_dataset_schema_official_urls_and_evidence(self):
        self.assertTrue(self.hiihto_rows)
        names = [r['kunta'] for r in self.hiihto_rows]
        codes = [r['kuntanumero'] for r in self.hiihto_rows]
        self.assertEqual(len(set(names)), len(self.hiihto_rows))
        self.assertEqual(len(set(codes)), len(self.hiihto_rows))

        tax_by_code = {r['kuntanumero']: r for r in self.tax_rows}
        for row in self.hiihto_rows:
            ref = tax_by_code[row['kuntanumero']]
            self.assertEqual(row['kunta'], ref['kunta'])
            self.assertEqual(row['maakuntanumero'], ref['maakuntanumero'])
            self.assertEqual(row['asukasluku'], ref['asukasluku'])
            self.assertIn(row['viikko'], (8, 9, 10))
            self.assertEqual(row['talviloma'], hiihtoloma.WEEK_DATES[row['viikko']])
            aland = row['maakuntanumero'] == 21
            self.assertEqual(row['lukuvuosi_paattyy'], '8.6.2027' if aland else '5.6.2027')
            self.assertIn(row['kevat_alkaa'], ('4.1.2027', '7.1.2027', '11.1.2027', *(('8.1.2027',) if aland else ())))

            parsed = urlsplit(row['lahde_url'])
            self.assertEqual(parsed.scheme, 'https', row['kunta'])
            hostname = (parsed.hostname or '').lower().rstrip('.')
            # A few towns publish on their own part of a shared service: a decision register and a school site.
            own_elsewhere = ('perho.com', 'kemijarvi.oncloudos.com', 'karkola.oncloudos.com', 'rautavaara.oncloudos.com', 'dynastyjulkaisu.pohjoiskarjala.net',
                             'kuhmoistenyhtenaiskoulu.fi.edukuhmoinen.net')
            self.assertTrue(hostname.endswith(('.fi', '.ax', 'peda.net')) or hostname in own_elsewhere, row['lahde_url'])
            self.assertIsNone(
                source_policy.domain_of(hostname, (*source_policy.DISTRIBUTORS, *source_policy.OUTLETS)),
                row['lahde_url'],
            )
            lower_url = row['lahde_url'].lower()
            # "sivistys-ja-vapaa-aika/perusopetus" is the school department of a small town.
            for non_school in () if '/perusopetus/' in lower_url else (
                'kansalaisopisto', 'virtaopisto', 'musiikkiopisto',
                'uimahalli', 'liikunta', 'eskari', '/esiopetus/', 'vapaa-aika', 'kuvataide', 'taidekoulu',
            ):
                self.assertNotIn(non_school, lower_url, f'{row["kunta"]} cites non-school URL: {row["lahde_url"]}')

        guide_evidence.validate_guide(self.hiihto_guide)
        guide_evidence.validate_guide(self.pension_guide)

    def test_population_share_math_and_verified_exceptions(self):
        total_finland = sum(r['asukasluku'] for r in self.tax_rows)
        self.assertGreater(total_finland, 0)
        covered = sum(r['asukasluku'] for r in self.hiihto_rows)
        self.assertLessEqual(covered, total_finland)

        by_week = {w: [r for r in self.hiihto_rows if r['viikko'] == w] for w in (8, 9, 10)}
        self.assertEqual(sum(map(len, by_week.values())), len(self.hiihto_rows))
        pops = {w: sum(r['asukasluku'] for r in by_week[w]) for w in (8, 9, 10)}
        self.assertEqual(sum(pops.values()), covered)

        shares = [Decimal(hiihtoloma._pct(pops[w], covered).replace(',', '.')) for w in (8, 9, 10)]
        self.assertLessEqual(abs(sum(shares) - Decimal('100.0')), Decimal('0.2'))

        for population in (covered, total_finland, *pops.values()):
            self.assertIn(f'{population:,}'.replace(',', ' '), self.hiihto_html)
        for numerator, denominator in ((covered, total_finland), *((pops[w], covered) for w in (8, 9, 10))):
            self.assertIn(hiihtoloma._pct(numerator, denominator) + ' %', self.hiihto_html)

        # Riihimäki exception in Kanta-Häme
        kanta_hame = {r['kunta']: r['viikko'] for r in self.hiihto_rows if r['maakuntanumero'] == 5}
        self.assertEqual(kanta_hame['Riihimäki'], 8)
        for peer in ('Forssa', 'Hämeenlinna', 'Janakkala'):
            self.assertEqual(kanta_hame[peer], 9)
        self.assertIn('Hausjärvi, Loppi, Riihimäki ja Ypäjä lomailevat viikolla 8', self.hiihto_html)
        self.assertIn('Karvia lomailee viikolla 9', self.hiihto_html)

    def test_first_school_day_leads_until_the_last_schools_are_back(self):
        build = lambda stamp: next(g for g in utility_guides.guides(datetime.fromisoformat(stamp)) if g['path'] == HIIHTOLOMA_PATH)
        before, last, after = (build(s) for s in ('2026-12-28T08:00:00+02:00', '2027-01-11T08:00:00+02:00', '2027-01-12T08:00:00+02:00'))
        self.assertIn('Koulut alkavat joululoman', before['answer'])
        self.assertIn('Koulut alkoivat joululoman', last['answer'])
        self.assertIn('Vasta maanantaina 11.1. ne alkavat Tampereella ja 12 muussa', last['answer'])
        self.assertIn('sekä Luodossa Pohjanmaalla', last['answer'])
        self.assertEqual(sum(r['kevat_alkaa'] == '11.1.2027' for r in self.hiihto_rows), 14)
        # The adult education centres open one by one in January (test_kansalaisopistot.py); the school answers stand still.
        school = lambda guide: [s for s in guide['sections'] if s[0] != kansalaisopistot.SECTION]
        self.assertEqual(school(before), school(last))
        self.assertIn('torstaina 7.1.2027', before['answer'])
        self.assertIn('milloin koulu alkaa', before['sections'][0][0])
        self.assertTrue(after['answer'].startswith('Hiihtoloma on viikolla 8'))
        self.assertNotIn('koulu 7.1.', after['sections'][0][1])
        self.assertCountEqual([s for s, _ in before['sections']], [s for s, _ in after['sections']])
        rows = {r['kunta']: r['kevat_alkaa'] for r in self.hiihto_rows}
        # Read on the towns' own pages 27 Dec 2026. Palkane's preschool starts 7.1., its schools 11.1.
        for town, day in {'Tampere': '11.1.2027', 'Pälkäne': '11.1.2027', 'Orivesi': '11.1.2027', 'Mikkeli': '4.1.2027',
                          'Kankaanpää': '4.1.2027', 'Inari': '4.1.2027', 'Laihia': '4.1.2027', 'Maarianhamina': '8.1.2027',
                          'Helsinki': '7.1.2027', 'Parikkala': '7.1.2027',
                          'Luoto': '11.1.2027', 'Närpiö': '4.1.2027', 'Orimattila': '4.1.2027', 'Raasepori': '7.1.2027'}.items():
            self.assertEqual(rows[town], day, town)
        self.assertEqual({r['maakuntanumero'] for r in self.hiihto_rows if r['kevat_alkaa'] == '11.1.2027' and r['kunta'] != 'Luoto'}, {6})
        entry = lambda stamp: services._window(HIIHTOLOMA_PATH, datetime.fromisoformat(stamp)).name
        self.assertEqual(entry('2027-01-11T23:00:00+02:00'), 'Koulut alkavat 4.–11.1.2027')
        self.assertEqual(entry('2027-01-12T00:30:00+02:00'), 'Hiihtoloma 2027')

    def test_csv_download_jsonld_lookup_tables_and_preserved_sections(self):
        self.assertIn(f'href="{HIIHTOLOMA_PATH}hiihtoloma-2027.csv"', self.hiihto_html)
        csv_text = (self.output / HIIHTOLOMA_PATH.strip('/') / 'hiihtoloma-2027.csv').read_text(encoding='utf-8')
        self.assertEqual(
            csv_text.splitlines()[0],
            'kunta;kuntanumero;maakuntanumero;maakunta;asukasluku;viikko;talviloma_2027;'
            'kevat_alkaa;lukuvuosi_paattyy;lahde_nimi;lahde_url',
        )
        exported = list(csv.DictReader(io.StringIO(csv_text), delimiter=';'))
        self.assertEqual(len(exported), len(self.hiihto_rows))
        by_name = {r['kunta']: r for r in exported}
        for row in self.hiihto_rows:
            rec = by_name[row['kunta']]
            self.assertEqual(int(rec['kuntanumero']), row['kuntanumero'])
            self.assertEqual(int(rec['maakuntanumero']), row['maakuntanumero'])
            self.assertEqual(int(rec['asukasluku']), row['asukasluku'])
            self.assertEqual(int(rec['viikko']), row['viikko'])
            self.assertEqual(rec['talviloma_2027'], row['talviloma'])
            self.assertEqual(rec['kevat_alkaa'], row['kevat_alkaa'])
            self.assertEqual(rec['lahde_url'], row['lahde_url'])
            self.assertEqual(rec['maakunta'], kunnallisvero.REGIONS[row['maakuntanumero']])

        schemas = {
            s['@type']: s
            for s in map(json.loads, re.findall(r'<script type="application/ld\+json">(.*?)</script>', self.hiihto_html))
        }
        for kind in ('WebPage', 'Article', 'Dataset'):
            self.assertEqual(schemas[kind]['dateModified'], hiihtoloma.UPDATED)
            self.assertNotIn('datePublished', schemas[kind])
        self.assertEqual(
            schemas['Dataset']['distribution']['contentUrl'],
            utility_guides.ORIGIN + HIIHTOLOMA_PATH + 'hiihtoloma-2027.csv',
        )
        upd_y, upd_m, upd_d = hiihtoloma.UPDATED.split('-')
        self.assertIn(f'<time datetime="{hiihtoloma.UPDATED}">{int(upd_d)}.{int(upd_m)}.{upd_y}</time>', self.hiihto_html)

        # Interactive .guide-lookup picker & unique IDs matching rows in #kaikki-kunnat
        body = self.hiihto_html.split('<article class="story', 1)[1].split('</article>', 1)[0]
        self.assertIn('class="guide-town-jump guide-lookup"', body)
        self.assertIn('id="guide-picker" hidden', body)
        self.assertIn('<label for="guide-town">', body)
        self.assertIn('id="guide-go"', body)
        self.assertNotIn('<script', body)
        options = re.findall(r'<option value="([^"]+)">', body)
        self.assertEqual(len(options), len(self.hiihto_rows))
        self.assertEqual(len(set(options)), len(self.hiihto_rows))
        ids = re.findall(r' id="([^"]+)"', body)
        self.assertEqual(len(ids), len(set(ids)))
        for anchor in options:
            self.assertIn(f'<tr role="row" id="{anchor}">', body)

        # All 70 municipal sources linked directly in rendered HTML
        for row in self.hiihto_rows:
            self.assertIn(f'href="{html.escape(row["lahde_url"])}"', body)

        # Preserved calendar & editorial sections
        for phrase in (
            'Joululoma 2026 ja kevätlukukauden alku',
            'ke 6.1.2027', 'pitkäperjantai 26.3.', 'ma 29.3.2027',
            'la 1.5.2027', 'to 6.5.2027', 'la 5.6.2027', '189 koulupäivää',
            'Mitä tästä ei voi päätellä?',
        ):
            self.assertIn(phrase, body)

    def test_services_exposes_all_places_dynamically(self):
        self.assertCountEqual(hiihtoloma.places(), [r['kunta'] for r in self.hiihto_rows])
        winter = datetime.fromisoformat('2027-01-15T12:00:00+02:00')
        all_guides = utility_guides.guides(winter)
        events = {g['path']: utility_guides.guide_events(g) for g in all_guides}
        cat = services.catalogue(winter, all_guides, events)
        entry = cat[HIIHTOLOMA_PATH]
        self.assertTrue(entry.current)
        self.assertEqual(set(entry.places), set(hiihtoloma.places()))
        self.assertEqual(len(entry.places), len(self.hiihto_rows))
        for sample in ('Helsinki', 'Riihimäki', 'Vihti', 'Kangasala', 'Heinola', 'Hollola', 'Äänekoski'):
            self.assertIn(sample, entry.places)
        # Local continuation matching works for newly verified municipalities
        subj = continuations.subject({}, {'category': 'Kotimaa', 'title': 'Riihimäellä hiihtoloma 2027 alkaa helmikuussa'})
        matched = continuations.match_service(subj, services.current(cat))
        self.assertIsNotNone(matched)
        self.assertEqual(matched.path, HIIHTOLOMA_PATH)

    def test_pensions_2027_uses_stm_confirmed_figures_and_no_stale_estimates(self):
        self.assertRegex(self.pension_guide['updated'], r'^\d{4}-\d{2}-\d{2}$')
        self.assertIn(f'<time datetime="{self.pension_guide["updated"]}">', self.pension_html)
        schemas = [
            json.loads(raw)
            for raw in re.findall(r'<script type="application/ld\+json">(.*?)</script>', self.pension_html)
        ]
        self.assertEqual(schemas[0]['dateModified'], self.pension_guide['updated'])

        for required in (
            '2,58', '3184', '3104', '1,773', '1,712', '3,56', '0,98',
            '0,94453', '5,547', '65 vuotta', '62 vuotta', '63 vuotta',
            '1 013,39', '804,93', '718,63', '650,56',
            '0,88', '1,31',
            utility_guides.STM_PENSION_INDEX_SOURCE,
            utility_guides.STM_LIFE_EXPECTANCY_SOURCE,
        ):
            self.assertIn(required, self.pension_html)

        # Euro-impact table rows verified
        for pension, inc_m, new_m, inc_y in (
            ('1 000 €', '+25,80 €', '1 025,80 €', '+309,60 €'),
            ('1 500 €', '+38,70 €', '1 538,70 €', '+464,40 €'),
            ('2 000 €', '+51,60 €', '2 051,60 €', '+619,20 €'),
            ('2 500 €', '+64,50 €', '2 564,50 €', '+774,00 €'),
            ('3 000 €', '+77,40 €', '3 077,40 €', '+928,80 €'),
            ('4 000 €', '+103,20 €', '4 103,20 €', '+1 238,40 €'),
        ):
            self.assertIn(
                f'<tr><th scope="row">{pension}</th><td>{inc_m}</td><td>{new_m}</td><td>{inc_y}</td></tr>',
                self.pension_html,
            )

        # Zero stale October ETK estimates remain
        for stale in (
            'lokakuun lopussa',
            'ETK:n arvion mukaan',
            'Eläketurvakeskuksen arvion mukaan',
            'Eläketurvakeskuksen ennakkoarvion',
            'on arvio, kunnes',
            'noin 2,6',
            'noin 3,5',
            'etk.fi/ajankohtaista/ennakkoarvio',
        ):
            self.assertNotIn(stale, self.pension_html)

    def test_no_disclaimers_and_plain_white_light_surfaces(self):
        hiihto_src = Path(hiihtoloma.__file__).read_text(encoding='utf-8')
        for phrase in test_no_disclaimers.BANNED:
            self.assertNotIn(phrase, hiihto_src)
            self.assertNotIn(phrase, self.hiihto_html)
            self.assertNotIn(phrase, self.pension_html)
        for label, rendered in (('hiihtoloma', self.hiihto_html), ('elakkeet', self.pension_html)):
            article = rendered.split('<article class="story', 1)[1].split('</article>', 1)[0]
            self.assertNotIn('style=', article, f'{label} must not inject inline styles/backgrounds')

    def test_hiihtoloma_and_pensions_have_markdown_mirrors_visible_faq_and_llms_entries(self):
        # Markdown mirror + alternate link + clean Markdown tables & CSV download
        md_file = self.output / HIIHTOLOMA_PATH.strip('/') / 'index.md'
        self.assertTrue(md_file.is_file())
        md = md_file.read_text(encoding='utf-8')
        self.assertIn(
            f'<link rel="alternate" type="text/markdown" href="{utility_guides.ORIGIN}{HIIHTOLOMA_PATH}index.md">',
            self.hiihto_html,
        )
        self.assertTrue(md.startswith('# ' + self.hiihto_guide['title']))
        self.assertIn(f'{utility_guides.ORIGIN}{HIIHTOLOMA_PATH}hiihtoloma-2027.csv', md)
        self.assertIn('| Lomaviikko | Ajankohta | Kunnat | Asukkaat ja osuus |', md)
        self.assertIn('| Kunta | Maakunta | Viikko | Talviloma 2027 | Kevätlukukausi alkaa | Lähde |', md)
        self.assertNotIn('<select', md.lower())

        # Visible-only FAQPage JSON-LD on both upgraded guides, keeping WebPage first
        for path, rendered, min_qs in (
            (HIIHTOLOMA_PATH, self.hiihto_html, 4),
            (ELAKKEET_PATH, self.pension_html, 3),
        ):
            schemas = [
                json.loads(raw)
                for raw in re.findall(r'<script type="application/ld\+json">(.*?)</script>', rendered)
            ]
            self.assertEqual(schemas[0]['@type'], 'WebPage', path)
            faqs = [s for s in schemas if s.get('@type') == 'FAQPage']
            self.assertEqual(len(faqs), 1, path)
            questions = [q['name'] for q in faqs[0]['mainEntity']]
            self.assertGreaterEqual(len(questions), min_qs, path)
            for q in questions:
                self.assertTrue(q.endswith('?'), q)
                self.assertNotEqual(q, 'Mitä tästä ei voi päätellä?')
                self.assertIn(f'<h2>{q}</h2>', rendered.replace('&shy;', ''))  # long words carry soft hyphens

        # llms.txt & llms-full.txt expose both guides, markdown mirrors, and hiihtoloma CSV
        llms_text = llms_exports.llms_txt(NOW)
        llms_full = llms_exports.llms_full_txt(NOW)
        self.assertIn(f'{utility_guides.ORIGIN}{HIIHTOLOMA_PATH}', llms_text)
        self.assertIn(f'[Markdown]({utility_guides.ORIGIN}{HIIHTOLOMA_PATH}index.md)', llms_text)
        self.assertIn(f'[CSV]({utility_guides.ORIGIN}{HIIHTOLOMA_PATH}hiihtoloma-2027.csv)', llms_text)
        self.assertIn(f'{utility_guides.ORIGIN}{HIIHTOLOMA_PATH}', llms_full)
        self.assertIn(f'{utility_guides.ORIGIN}{HIIHTOLOMA_PATH}index.md', llms_full)
        self.assertIn(f'{utility_guides.ORIGIN}{HIIHTOLOMA_PATH}hiihtoloma-2027.csv', llms_full)
        self.assertNotIn('**Hae oma kunta**', llms_full)
        self.assertIn('2,58', llms_full)
        self.assertIn('3184', llms_full)


if __name__ == '__main__':
    unittest.main()
