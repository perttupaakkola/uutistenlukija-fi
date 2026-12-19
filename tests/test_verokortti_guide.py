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
from urllib.parse import urlsplit
from xml.etree import ElementTree

from news_mvp import (
    continuations,
    guide_evidence,
    kunnallisvero,
    publish,
    services,
    site,
    utility_guides,
    verokortti,
)
from tests.test_no_disclaimers import BANNED as DISCLAIMER_BANNED

PATH = '/oppaat/verokortti-2027/'
NOW = datetime.fromisoformat('2026-12-17T12:00:00+02:00')


class EmptyStore:
    def articles(self):
        return []

    def mark_rendered(self, ids):
        pass


class VerokorttiGuide(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.guides = {g['path']: g for g in utility_guides.guides(NOW)}
        cls.guide = cls.guides[PATH]
        cls.directory = tempfile.TemporaryDirectory(prefix='verokortti-test-')
        cls.addClassCleanup(cls.directory.cleanup)
        cls.output = Path(cls.directory.name)
        site.render_site(EmptyStore(), cls.output, public=True)
        cls.rendered = (cls.output / PATH.strip('/') / 'index.html').read_text(encoding='utf-8')

    def test_state_tax_brackets_continuity_and_exact_calculations(self):
        # Every bracket base tax must equal the exact accumulated tax at the previous upper bound.
        for table in (verokortti.BRACKETS_2026, verokortti.BRACKETS_2027):
            for prev, nxt in zip(table, table[1:]):
                lo, hi, base, rate = prev
                self.assertEqual(hi, nxt[0])
                expected_base = (base + (hi - lo) * rate / Decimal('100')).quantize(Decimal('0.01'))
                self.assertEqual(expected_base, nxt[2])

        # Exact threshold increases (+700, +1000, +1300, +1700).
        indexation = verokortti.bracket_indexation()
        self.assertEqual(
            [row['threshold_diff'] for row in indexation],
            [Decimal('0'), Decimal('700'), Decimal('1000'), Decimal('1300'), Decimal('1700')],
        )
        self.assertEqual(
            [row['threshold_pct'] for row in indexation[1:]],
            [Decimal('3.18'), Decimal('3.07'), Decimal('3.24'), Decimal('3.26')],
        )

        # Exact Decimal state tax and payroll fee impacts for all benchmark incomes.
        expected = {
            Decimal('20000'): (Decimal('2528.00'), Decimal('2528.00'), Decimal('0.00'), Decimal('-42.00'), Decimal('-42.00'), Decimal('-3.50')),
            Decimal('25000'): (Decimal('3350.80'), Decimal('3306.28'), Decimal('-44.52'), Decimal('-52.50'), Decimal('-97.02'), Decimal('-8.09')),
            Decimal('35000'): (Decimal('5520.80'), Decimal('5363.78'), Decimal('-157.02'), Decimal('-73.50'), Decimal('-230.52'), Decimal('-19.21')),
            Decimal('45000'): (Decimal('8692.80'), Decimal('8496.78'), Decimal('-196.02'), Decimal('-94.50'), Decimal('-290.52'), Decimal('-24.21')),
            Decimal('60000'): (Decimal('14016.05'), Decimal('13747.78'), Decimal('-268.27'), Decimal('-126.00'), Decimal('-394.27'), Decimal('-32.86')),
            Decimal('80000'): (Decimal('21516.05'), Decimal('21247.78'), Decimal('-268.27'), Decimal('-168.00'), Decimal('-436.27'), Decimal('-36.36')),
        }
        impacts = {row['income']: row for row in verokortti.income_impacts()}
        self.assertEqual(set(impacts), set(expected))
        for income, (s26, s27, sdiff, fdiff, annual, monthly) in expected.items():
            row = impacts[income]
            self.assertEqual(row['state_2026'], s26)
            self.assertEqual(row['state_2027'], s27)
            self.assertEqual(row['state_diff'], sdiff)
            self.assertEqual(row['fees_diff'], fdiff)
            self.assertEqual(row['combined_annual'], annual)
            self.assertEqual(row['combined_monthly'], monthly)

    def test_payroll_rates_thresholds_and_deductions_verified(self):
        self.assertEqual(verokortti.payroll_fee_rate(Decimal('35000'), 2026), Decimal('9.07'))
        self.assertEqual(verokortti.payroll_fee_rate(Decimal('35000'), 2027), Decimal('8.86'))
        # Below daily allowance threshold (17 255 / 17 870 EUR), daily allowance is 0.00 %.
        self.assertEqual(verokortti.payroll_fee_rate(Decimal('15000'), 2026), Decimal('8.19'))
        self.assertEqual(verokortti.payroll_fee_rate(Decimal('15000'), 2027), Decimal('8.04'))
        self.assertEqual(verokortti.payroll_fee_rate(Decimal('17500'), 2026), Decimal('9.07'))
        self.assertEqual(verokortti.payroll_fee_rate(Decimal('17500'), 2027), Decimal('8.04'))

        # Commuting deduction math (deductible 800 -> 900, max 7000 -> 7800, breakeven 7900).
        self.assertEqual(verokortti.commute_deduction(Decimal('900'), 2027), Decimal('0'))
        self.assertEqual(verokortti.commute_deduction(Decimal('2000'), 2026), Decimal('1200'))
        self.assertEqual(verokortti.commute_deduction(Decimal('2000'), 2027), Decimal('1100'))
        self.assertEqual(verokortti.commute_deduction(Decimal('7900'), 2026), Decimal('7000'))
        self.assertEqual(verokortti.commute_deduction(Decimal('7900'), 2027), Decimal('7000'))
        self.assertEqual(verokortti.commute_deduction(Decimal('8700'), 2027), Decimal('7800'))
        self.assertEqual(verokortti.commute_deduction(Decimal('12000'), 2027), Decimal('7800'))

        for fact in (
            '24.11.–8.12.2026', '1.1.2027', '12 kuukaudelle', 'lomaraha', '18.12.2026',
            'ei ole mukana työttömyyskassamaksua',
            '7,30 %', '0,89 %', '0,74 %', '0,88 %', '0,82 %', '17 870 €', '17 255 €',
            '1,10 %', '1,11 %', '1,49 %', '1,50 %', '9,07 %', '8,86 %',
            '900 €', '7 800 €', '8 700 €', '0,28 €/km', '2 100 euroa', '150 euroa',
            '2,50 %', '15 150 €', '160 €',
            '230,52 €/v', '290,52 €/v', '394,27 €/v', '436,27 €/v',
        ):
            self.assertIn(fact, self.rendered)

    def test_municipal_tax_spread_computed_from_official_dataset(self):
        comp = verokortti.municipal_comparison()
        self.assertEqual(comp['income'], Decimal('40000'))
        self.assertEqual(comp['total_municipalities'], 308)
        self.assertEqual(comp['raising_count'], 29)
        self.assertEqual(comp['lowering_count'], 11)
        self.assertEqual(comp['lowest']['kunta'], 'Kauniainen')
        self.assertEqual(comp['highest']['kunta'], 'Pomarkku')
        self.assertEqual(comp['largest_raise']['kunta'], 'Koski Tl')
        self.assertEqual(comp['spread_pct'], Decimal('6.2'))
        self.assertEqual(comp['spread_annual'], Decimal('2480.00'))
        self.assertEqual(comp['spread_monthly'], Decimal('206.67'))

        names = [row['kunta'] for row in comp['entries']]
        for expected_city in ('Kauniainen', 'Helsinki', 'Espoo', 'Tampere', 'Vantaa', 'Oulu', 'Turku', 'Koski Tl', 'Pomarkku'):
            self.assertIn(expected_city, names)

        for phrase in ('Kauniainen', 'Pomarkku', 'Koski Tl', '2 480,00 €', '206,67 €/kk', '+480,00 €', '/oppaat/kunnallisvero-2027/'):
            self.assertIn(phrase, self.rendered)

    def test_csv_download_written_and_round_trips_key_figures(self):
        self.assertIn(f'href="{PATH}{verokortti.CSV_NAME}"', self.rendered)
        csv_path = self.output / PATH.strip('/') / verokortti.CSV_NAME
        self.assertTrue(csv_path.is_file())
        text = csv_path.read_text(encoding='utf-8')
        self.assertEqual(text.splitlines()[0], 'ryhma;kohde;arvo_2026;arvo_2027;muutos;yksikko;huomio')
        rows = list(csv.DictReader(io.StringIO(text), delimiter=';'))
        groups = {row['ryhma'] for row in rows}
        self.assertEqual(groups, {'tuloveroasteikko', 'palkansaajan_maksut', 'vahennykset',
                                  'tulotasovaikutus', 'kunnallisvero_40000'})
        by_key = {(row['ryhma'], row['kohde']): row for row in rows}
        self.assertEqual(by_key[('palkansaajan_maksut', 'Työttömyysvakuutusmaksu (palkansaaja)')]['arvo_2027'], '0,74')
        self.assertEqual(by_key[('palkansaajan_maksut', 'Päivärahamaksu (tulot vähintään tulorajan)')]['arvo_2027'], '0,82')
        self.assertEqual(by_key[('tulotasovaikutus', '45 000 EUR: yhdistetty muutos (vuosi)')]['muutos'], '-290,52')
        self.assertEqual(by_key[('kunnallisvero_40000', 'Koski Tl')]['muutos'], '+480,00')

    def test_schemas_official_sources_evidence_and_no_alv_or_disclaimers(self):
        guide_evidence.validate_guide(self.guide)

        # Every external href inside the guide must point to official Finnish public sources.
        allowed_hosts = {'vero.fi', 'finlex.fi', 'valtioneuvosto.fi'}
        for _, fragment in self.guide['sections']:
            for href in re.findall(r'href="([^"]+)"', fragment):
                if href.startswith(('http://', 'https://')):
                    host = (urlsplit(href).hostname or '').lower().removeprefix('www.')
                    self.assertIn(host, allowed_hosts, f'Non-official external link: {href}')

        self.assertIsNotNone(re.fullmatch(r'\d{4}-\d{2}-\d{2}', verokortti.UPDATED))
        year, month, day = verokortti.UPDATED.split('-')
        expected_time = f'<time datetime="{verokortti.UPDATED}">{int(day)}.{int(month)}.{year}</time>'
        schemas = {s['@type']: s for s in map(json.loads, re.findall(
            r'<script type="application/ld\+json">(.*?)</script>', self.rendered))}
        for kind in ('WebPage', 'Article', 'Dataset'):
            self.assertEqual(schemas[kind]['dateModified'], verokortti.UPDATED)
        dataset = schemas['Dataset']
        self.assertEqual(dataset['creator']['name'], 'Verohallinto')
        self.assertEqual(dataset['distribution']['contentUrl'],
                         utility_guides.ORIGIN + PATH + verokortti.CSV_NAME)
        self.assertIn(expected_time, self.rendered)

        # Honest facts: never list ALV 13,5 % as a 2027 change, and no banned disclaimers.
        self.assertNotIn('13,5 %', self.rendered)
        self.assertNotIn('13,5%', self.rendered)
        self.assertNotIn('ALV', self.rendered)
        self.assertNotIn('arvonlisävero', self.rendered.lower())
        source_text = Path(verokortti.__file__).read_text(encoding='utf-8')
        for banned in DISCLAIMER_BANNED:
            self.assertNotIn(banned, source_text)
            self.assertNotIn(banned, self.rendered)

    def test_service_window_continuations_crosslinks_and_sitemap(self):
        events = {g['path']: utility_guides.guide_events(g) for g in self.guides.values()}
        for stamp, expected_current in (
            ('2026-12-14T12:00:00+02:00', False),
            ('2026-12-17T00:00:00+02:00', True),
            ('2027-01-15T12:00:00+02:00', True),
            ('2027-04-01T00:00:00+03:00', False),
        ):
            now = datetime.fromisoformat(stamp)
            cat = services.catalogue(now, list(self.guides.values()), events)
            self.assertEqual(cat[PATH].current, expected_current, stamp)
            self.assertEqual(cat[PATH].topic, 'tax-card')

        # Continuation matcher links tax card / unemployment insurance fee stories when current.
        cat_jan = services.catalogue(datetime.fromisoformat('2027-01-15T12:00:00+02:00'),
                                     list(self.guides.values()), events)
        subj = continuations.subject({}, {'category': 'Talous', 'title': 'Vuoden 2027 verokortti astuu voimaan tammikuussa'})
        matched = continuations.match_service(subj, services.current(cat_jan))
        self.assertIsNotNone(matched)
        self.assertEqual(matched.path, PATH)

        # Cross-links exist in both directions across the finance guides.
        for peer in ('/oppaat/kunnallisvero-2027/', '/oppaat/elakkeet-2027/', '/oppaat/veronpalautus-2026/'):
            self.assertIn(peer, [url for url, _ in self.guide['related']])
            self.assertIn(PATH, [url for url, _ in self.guides[peer]['related']])

        # Listing and published sitemap include /oppaat/verokortti-2027/.
        listing = (self.output / 'oppaat/index.html').read_text(encoding='utf-8')
        self.assertIn(f'href="{PATH}"', listing)
        tree = ast.parse(Path(publish.__file__).read_text(encoding='utf-8'))
        bundle = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == 'public_bundle')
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
