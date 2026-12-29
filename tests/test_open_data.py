"""Downloadable tables: same facts as the page, and dataset descriptions a search engine accepts."""
import csv
from datetime import datetime
import io
import re
import unittest

from news_mvp import terveysmaksut, utility_guides, vauvaraha

NOW = datetime.fromisoformat('2026-12-29T10:00:00+02:00')


def table(text):
    return list(csv.DictReader(io.StringIO(text), delimiter=';'))


class OpenData(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.guides = {g['path']: g for g in utility_guides.guides(NOW)}

    def test_fee_table_keeps_an_untold_price_empty(self):
        rows = table(self.guides['/oppaat/elakkeet-2027/']['downloads'][terveysmaksut.CSV_NAME])
        self.assertEqual([r['hyvinvointialue'] for r in rows], [r['alue'] for r in terveysmaksut.areas()])
        for row, source in zip(rows, terveysmaksut.areas()):
            self.assertEqual(row['laakarikaynti_1_3_2027_eur'], source['maalis'] or '')
            self.assertTrue(row['laakarikaynti_1_3_2027_eur'] or row['huomautus'], row)
            self.assertTrue(row['lahde_url'].startswith('https://'))

    def test_bonus_table_has_every_town_with_its_code(self):
        rows = table(self.guides['/oppaat/kelan-maksupaivat-2026-2027/']['downloads'][vauvaraha.CSV_NAME])
        value = vauvaraha.data()
        self.assertEqual([r['kunta'] for r in rows], [r['kunta'] for r in value['kunnat'] + value['loppuu']])
        self.assertEqual({r['kunta'] for r in rows if r['tilanne'] == 'paattyy'}, {'Nousiainen', 'Savitaipale', 'Ähtäri'})
        self.assertTrue(all(re.fullmatch(r'\d{3}', r['kuntanumero']) and r['maakunta'] for r in rows))
        self.assertEqual(next(r for r in rows if r['kunta'] == 'Luhanka')['kuntanumero'], '435')

    def test_each_linked_table_is_built(self):
        for guide in self.guides.values():
            text = ''.join(body for _, body in guide['sections'])
            for path, name in re.findall(r'href="(/oppaat/[^"/]+/)([^"/]+\.csv)"', text):
                self.assertIn(name, self.guides[path].get('downloads', {}), guide['path'])

    def test_dataset_descriptions_name_a_licence_only_as_an_address(self):
        found = 0
        for guide in self.guides.values():
            for schema in guide.get('structured_data', ()):
                if schema.get('@type') != 'Dataset':
                    continue
                found += 1
                self.assertTrue(schema.get('license', 'https://').startswith('https://'), guide['path'])
                self.assertTrue(50 <= len(schema['description']) <= 5000, guide['path'])
        self.assertGreaterEqual(found, 5)


if __name__ == '__main__':
    unittest.main()
