import csv
import io
import unittest

from news_mvp import joulukuusi

PATH = '/oppaat/joulukuusen-kerays-2027/'


class TreeCollectionGuide(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.guide = joulukuusi.guide(PATH, 'https://uutistenlukija.fi')
        cls.rows = {r['kunta']: r for r in joulukuusi.rows()}

    def test_each_municipality_once_with_source_and_price(self):
        self.assertEqual(len(self.rows), sum(len(a['towns']) for a in joulukuusi.AREAS))
        for row in self.rows.values():
            self.assertTrue(row['source'].startswith('https://'))
            self.assertTrue(row['hinta'] and row['tapa'])

    def test_checked_facts(self):
        self.assertEqual(self.rows['Tampere']['hinta'], '7,10 €')
        self.assertEqual(self.rows['Virrat']['hinta'], '9,65 €')
        self.assertIn('7.1.', self.rows['Helsinki']['tapa'])
        self.assertIn('6.1.', self.rows['Jyväskylä']['tapa'])
        self.assertIn('17.1.', self.rows['Rovaniemi']['tapa'])
        self.assertEqual(self.rows['Kuopio']['hinta'], '0 €')
        self.assertEqual(self.rows['Vaasa']['alue'], 'Stormossen')
        self.assertIn('17.1.', self.rows['Joensuu']['tapa'])
        self.assertEqual(self.rows['Ulvila']['hinta'], '0 €')
        self.assertFalse(self.rows['Jämsä']['dated'])  # the city's page is from December 2025
        self.assertIn('puujätteen', self.rows['Kankaanpää']['tapa'])
        self.assertFalse(self.rows['Muhos']['dated'])  # brushwood rule, not a tree notice
        self.assertEqual(len(self.rows), 248)
        self.assertEqual(sum(len(stops) for _, stops in joulukuusi.KYMENLAAKSO), 27)

    def test_municipality_links_resolve_and_csv_matches(self):
        body = ''.join(html for _, html in self.guide['sections'])
        for row in self.rows.values():
            self.assertIn(f'id="{joulukuusi._anchor(row["alue"])}"', body)
        table = list(csv.DictReader(io.StringIO(self.guide['downloads'][joulukuusi.CSV_NAME]), delimiter=';'))
        self.assertEqual({r['kunta'] for r in table}, set(self.rows))

    def test_helsinki_pipe_district_points(self):
        body = dict(self.guide['sections'])['Helsinki: Jätkäsaaren, Kalasataman ja Kruunuvuorenrannan kuusipisteet']
        for text in ('Juutinraumankatu 10', 'Tukkutorinkuja 12', 'Turumankatu 15–17'):
            self.assertIn(text, body)

    def test_tampere_pipe_district_points_and_late_fee_in_jyvaskyla(self):
        body = dict(self.guide['sections'])['Tampere: Ranta-Tampellan ja Vuoreksen kuusipisteet']
        for text in ('13.1.2027', 'Helmisenraitti 1', 'Oskari Helmisen aukio'):
            self.assertIn(text, body)
        areas = dict(self.guide['sections'])['Ohjeet ja lähteet alueittain']
        self.assertIn('sekajäteastian vierelle viimeistään tammikuun aikana', areas)
        self.assertNotIn('bio- tai sekajäteastian', areas)
        self.assertEqual(self.rows['Jyväskylä']['hinta'], '0 €, myöhemmin 8,13 €')

    def test_standing_instructions_are_labelled(self):
        body = dict(self.guide['sections'])['Ohjeet ja lähteet alueittain']
        self.assertEqual(body.count('pysyvä ohje'), sum(not a['dated'] for a in joulukuusi.AREAS))


if __name__ == '__main__':
    unittest.main()
