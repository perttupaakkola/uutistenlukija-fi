import ast
import csv
import io
import json
import re
import tempfile
import unittest
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from xml.etree import ElementTree

from guide_helpers import render_at

from news_mvp import kunnallisvero, publish, site, utility_guides

PATH = '/oppaat/kunnallisvero-2027/'
NOW = datetime.fromisoformat('2026-12-09T12:00:00+00:00')


class EmptyStore:
    def articles(self):
        return []

    def mark_rendered(self, ids):
        pass


class KunnallisveroGuide(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = json.loads(kunnallisvero.DATA_PATH.read_text(), parse_float=Decimal)
        cls.guides = {g['path']: g for g in utility_guides.guides(NOW)}
        cls.guide = cls.guides[PATH]
        cls.directory = tempfile.TemporaryDirectory(prefix='kunnallisvero-test-')
        cls.addClassCleanup(cls.directory.cleanup)
        cls.output = Path(cls.directory.name)
        render_at(EmptyStore(), cls.output, NOW, public=True)
        cls.rendered = (cls.output / PATH.strip('/') / 'index.html').read_text()

    def test_computed_counts_and_headline(self):
        raising = sum(r['v2027'] > r['v2026'] for r in self.rows)
        lowering = sum(r['v2027'] < r['v2026'] for r in self.rows)
        unchanged = sum(r['v2027'] == r['v2026'] for r in self.rows)
        self.assertTrue(self.rows)
        self.assertEqual(raising + lowering + unchanged, len(self.rows))
        self.assertIn(f'{raising} kuntaa nostaa', self.guide['title'])
        for phrase in (f'nostaa {raising} kuntaa', f'laskee {lowering} kuntaa',
                       f'pitää {unchanged} kuntaa'):
            self.assertIn(phrase, self.guide['answer'])
        for number in (len(self.rows), raising, lowering, unchanged):
            self.assertIn(str(number), self.guide['description'])

    def test_finnish_rates_and_change_order(self):
        for name, old, new, change in (('Kouvola', '8,9', '9,1', '+0,2'),
                                       ('Koski Tl', '7,4', '8,6', '+1,2')):
            self.assertIn(f'<th scope="row">{name}</th><td>{new}</td>'
                          f'<td>{change}</td><td>{old}</td>', self.rendered)
        sections = dict(self.guide['sections'])
        by_name = {r['kunta']: r for r in self.rows}
        for heading, count, reverse in (('Kunnat, jotka nostavat veroa 2027', sum(r['v2027'] > r['v2026'] for r in self.rows), True),
                                        ('Kunnat, jotka laskevat veroa', sum(r['v2027'] < r['v2026'] for r in self.rows), False)):
            names = re.findall(r'<th scope="row">(.*?)</th>', sections[heading])
            self.assertEqual(len(names), count)
            changes = [by_name[name]['v2027'] - by_name[name]['v2026'] for name in names]
            self.assertEqual(changes, sorted(changes, reverse=reverse))
            self.assertTrue(all(c > 0 if reverse else c < 0 for c in changes))

    def test_answer_extremes_largest_increase_and_population(self):
        population = sum(r['asukasluku'] for r in self.rows if r['v2027'] > r['v2026'])
        self.assertGreater(population, 0)
        self.assertIn(f'{population:,}'.replace(',', ' ') + ' asukasta', self.guide['answer'])
        for phrase in ('Kauniainen (4,7 %)', 'Pomarkku (10,9 %)',
                       'Maarianhamina (17,0 %)', 'Kökar (19,7 %)',
                       'Koski Tl: 7,4 → 8,6 % eli 1,2 prosenttiyksikköä',
                       'Manner-Suomi', 'Ahvenanmaa'):
            self.assertIn(phrase, self.guide['answer'])
        self.assertIn('40 000 € × 0,1 / 100 = 40 €', self.rendered)
        self.assertIn('vähennykset huomiotta', self.rendered)

    def test_all_municipalities_grouped_under_region_anchors(self):
        full = dict(self.guide['sections'])[f'Kaikkien {len(self.rows)} kunnan veroprosentit maakunnittain']
        groups = re.findall(r'<h3 id="([^"]+)">([^<]+)</h3>(.*?)</section>', full)
        self.assertEqual(len(groups), len({r['maakuntanumero'] for r in self.rows}))
        by_region = {}
        for anchor, name, table in groups:
            self.assertIn(f'href="#{anchor}"', self.rendered)
            self.assertEqual(self.rendered.count(f'id="{anchor}"'), 1)
            by_region[name] = re.findall(r'<th scope="row">(.*?)</th>', table)
        self.assertEqual(sum(map(len, by_region.values())), len(self.rows))
        self.assertEqual(len({name for names in by_region.values() for name in names}), len(self.rows))
        for row in self.rows:
            self.assertIn(row['kunta'], by_region[kunnallisvero.REGIONS[row['maakuntanumero']]])
        for anchor in ('uusimaa', 'varsinais-suomi', 'paijat-hame', 'etela-pohjanmaa',
                       'pohjois-karjala', 'ahvenanmaa'):
            self.assertIn(f'<h3 id="{anchor}">', full)

    def test_twenty_largest_municipalities(self):
        largest = dict(self.guide['sections'])['Suurimmat kaupungit']
        names = re.findall(r'<th scope="row">(.*?)</th>', largest)
        self.assertEqual(names, [r['kunta'] for r in sorted(
            self.rows, key=lambda r: r['asukasluku'], reverse=True)[:20]])
        self.assertIn('<th scope="col">Asukasluku</th>', largest)

    def test_csv_download_round_trips_every_supplied_value(self):
        self.assertIn(f'href="{PATH}kunnallisvero-2027.csv"', self.rendered)
        text = (self.output / PATH.strip('/') / 'kunnallisvero-2027.csv').read_text()
        self.assertEqual(text.splitlines()[0], 'kunta;kuntanumero;maakuntanumero;maakunta;'
                         'asukasluku;v2026;v2027;muutos_prosenttiyksikkoa')
        exported = list(csv.DictReader(io.StringIO(text), delimiter=';'))
        self.assertEqual(len(exported), len(self.rows))
        by_name = {r['kunta']: r for r in exported}
        self.assertEqual(len(by_name), len(self.rows))
        for row in self.rows:
            record = by_name[row['kunta']]
            for key in ('kuntanumero', 'maakuntanumero', 'asukasluku'):
                self.assertEqual(int(record[key]), row[key])
            for key in ('v2026', 'v2027'):
                self.assertEqual(Decimal(record[key].replace(',', '.')), row[key])
            self.assertEqual(Decimal(record['muutos_prosenttiyksikkoa'].replace(',', '.')),
                             row['v2027'] - row['v2026'])
            self.assertEqual(record['maakunta'], kunnallisvero.REGIONS[row['maakuntanumero']])

    def test_schemas_sources_and_honest_dates(self):
        self.assertIsNotNone(re.fullmatch(r'\d{4}-\d{2}-\d{2}', kunnallisvero.UPDATED))
        year, month, day = kunnallisvero.UPDATED.split('-')
        expected_time = f'<time datetime="{kunnallisvero.UPDATED}">{int(day)}.{int(month)}.{year}</time>'
        schemas = {s['@type']: s for s in map(json.loads, re.findall(
            r'<script type="application/ld\+json">(.*?)</script>', self.rendered))}
        for kind in ('WebPage', 'Article', 'Dataset'):
            self.assertEqual(schemas[kind]['dateModified'], kunnallisvero.UPDATED)
        dataset = schemas['Dataset']
        self.assertEqual(dataset['creator']['name'], 'Verohallinto')
        self.assertNotIn('license', dataset)  # An address or nothing: dataset search refuses plain text.
        self.assertEqual(dataset['distribution']['contentUrl'],
                         utility_guides.ORIGIN + PATH + 'kunnallisvero-2027.csv')
        self.assertIn(expected_time, self.rendered)
        for url in (kunnallisvero.VERO_SOURCE, kunnallisvero.FINLEX_SOURCE,
                    kunnallisvero.KUNTALIITTO_SOURCE):
            self.assertIn(f'href="{url}"', self.rendered)
        future = next(g for g in utility_guides.guides(
            datetime.fromisoformat('2027-02-01T12:00:00+00:00')) if g['path'] == PATH)
        self.assertEqual(self.guide, future)

    def test_listing_related_links_and_published_sitemap(self):
        listing = (self.output / 'oppaat/index.html').read_text()
        self.assertIn(f'href="{PATH}"', listing)
        for path in ('/oppaat/veronpalautus-2026/', '/oppaat/elakkeet-2027/'):
            self.assertIn(PATH, [url for url, _ in self.guides[path]['related']])
        # Execute the publisher's real listing sitemap block, as in test_utility_guides.
        tree = ast.parse(Path(publish.__file__).read_text())
        bundle = next(n for n in tree.body if isinstance(n, ast.FunctionDef)
                      and n.name == 'public_bundle')
        start = next(i for i, n in enumerate(bundle.body) if isinstance(n, ast.Assign)
                     and any(isinstance(t, ast.Name) and t.id == 'listing_paths' for t in n.targets))
        end = next(i for i in range(start, len(bundle.body)) if isinstance(bundle.body[i], ast.Expr)
                   and isinstance(bundle.body[i].value, ast.Call)
                   and any(isinstance(arg, ast.Constant) and arg.value == 'sitemap.xml'
                           for arg in ast.walk(bundle.body[i].value)))
        code = compile(ast.Module(body=bundle.body[start:end + 1], type_ignores=[]),
                       publish.__file__, 'exec')
        exec(code, dict(vars(publish), site=self.output, entries=[]))
        sitemap = ElementTree.parse(self.output / 'sitemap.xml')
        self.assertIn(utility_guides.ORIGIN + PATH, [n.text for n in sitemap.findall(
            './/{http://www.sitemaps.org/schemas/sitemap/0.9}loc')])


if __name__ == '__main__':
    unittest.main()
