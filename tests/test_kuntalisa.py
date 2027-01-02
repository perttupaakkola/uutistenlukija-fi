"""Municipal supplement to the home care allowance, in the Kela payment-date guide."""
import csv
import html
import io
import re
import unittest
from datetime import datetime
from urllib.parse import urlsplit

from news_mvp import kunnallisvero, kuntalisa, utility_guides, vauvaraha

NEWSROOMS = ('yle.fi', 'hs.fi', 'is.fi', 'iltalehti.fi', 'mtvuutiset.fi')
PATH = '/oppaat/kelan-maksupaivat-2026-2027/'


class CareSupplement(unittest.TestCase):
    def setUp(self):
        self.data = kuntalisa.data()
        self.rows = {r['kunta']: r for r in self.data['kunnat']}
        self.text = kuntalisa.section()

    def test_each_town_once_from_its_own_source(self):
        everyone = [r['kunta'] for g in ('kunnat', 'auki', 'loppunut') for r in self.data[g]] + list(kuntalisa.NO_AMOUNT)
        self.assertEqual(len(everyone), len(set(everyone)))
        self.assertFalse(set(everyone) - {r['kunta'] for r in kunnallisvero.load_data()})
        for row in self.data['kunnat'] + self.data['auki'] + self.data['loppunut']:
            host = urlsplit(row['lahde']).hostname
            self.assertFalse(any(host == n or host.endswith('.' + n) for n in NEWSROOMS), row['kunta'])
            self.assertIn(html.escape(row['lahde']), self.text)
            self.assertTrue(re.compile(row['todiste']))

    def test_shown_amount_is_the_sorted_amount(self):
        for row in self.rows.values():
            if row['vertailu'] is not None:
                self.assertEqual(row['summa'], f'{row["vertailu"]} €', row['kunta'])
        self.assertEqual([k for k, r in self.rows.items() if r['vertailu'] is None], ['Seinäjoki'])

    def test_lead_names_the_largest_amounts(self):
        def paying(amount):
            return {k for k, r in self.rows.items() if r['vertailu'] == amount}
        self.assertEqual(max(r['vertailu'] or 0 for r in self.rows.values()), 500)
        self.assertEqual(paying(500), {'Pyhäjoki', 'Toivakka'})
        self.assertEqual(paying(400), {'Lestijärvi', 'Somero'})
        self.assertEqual(paying(350), {'Luhanka'})
        self.assertEqual([self.rows[k]['vertailu'] for k in ('Helsinki', 'Espoo', 'Kerava', 'Siikajoki', 'Kauhava', 'Tuusula', 'Sipoo')],
                         [264, 160, 160, 300, 300, 150, 175])

    def test_total_is_the_sum_of_its_parts(self):
        self.assertIn(f'{377.68 + 300:.2f}–{377.68 + 300 + 202.12:.2f} euroa'.replace('.', ','), self.text)

    def test_table_file_and_place_in_the_guide(self):
        guide = next(g for g in utility_guides.guides(datetime.fromisoformat('2027-01-02T10:00:00+02:00')) if g['path'] == PATH)
        names = [t for t, _ in guide['sections']]
        self.assertEqual(names.index(kuntalisa.SECTION), names.index(vauvaraha.SECTION) + 1)
        rows = list(csv.DictReader(io.StringIO(guide['downloads'][kuntalisa.CSV_NAME]), delimiter=';'))
        self.assertEqual(len(rows), sum(len(self.data[g]) for g in ('kunnat', 'auki', 'loppunut')))
        self.assertIn(kuntalisa.CSV_NAME, self.text)

    def test_the_page_opens_with_the_month_whose_payments_are_coming(self):
        def guide(value):
            return next(g for g in utility_guides.guides(datetime.fromisoformat(value)) if g['path'] == PATH)
        for value, month, first, last in (
                ('2027-01-02T10:00:00+02:00', 'tammikuussa 2027', 'ma 4.1. yleinen asumistuki', 'ti 26.1. lapsilisä'),
                ('2027-01-26T10:00:00+02:00', 'tammikuussa 2027', 'ma 4.1.', 'ti 26.1. lapsilisä'),
                ('2027-01-27T10:00:00+02:00', 'helmikuussa 2027', 'ma 1.2.', 'pe 26.2. lapsilisä'),
                ('2027-12-23T10:00:00+02:00', 'joulukuussa 2027', 'ke 1.12.', 'to 23.12. lapsilisä')):
            answer = guide(value)['answer']
            self.assertTrue(answer.startswith(f'Kelan ja eläkkeiden maksupäivät {month}: {first}'), answer)
            self.assertIn(last, answer)
            self.assertNotIn('2026', guide(value)['title'] + answer)
        self.assertTrue(guide('2027-12-24T10:00:00+02:00')['answer'].startswith('Vuoden 2027 kaikkien'))
        self.assertIn('joulukuun loppu', guide('2026-12-31T22:00:00+02:00')['title'])

    def test_both_municipal_lists_are_linked_above_the_payment_dates(self):
        guide = next(g for g in utility_guides.guides(datetime.fromisoformat('2027-01-03T10:00:00+02:00')) if g['path'] == PATH)
        page = utility_guides.render_guide(guide, lambda _t, body, *_a, **_k: body, False)
        for module in (vauvaraha, kuntalisa):
            self.assertLess(page.index(f'href="#{module.ANCHOR}"'), page.index('<p class="lead">'))
            self.assertEqual(page.count(f'<section id="{module.ANCHOR}">'), 1)


if __name__ == '__main__':
    unittest.main()
