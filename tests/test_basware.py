"""The Basware breach list: which stories carry it, and rows that a reader can check."""
import re
import unittest
from datetime import date

from news_mvp import basware, kunnallisvero, site

DAY = '2026-12-28T11:04:00+00:00'


def draft(text, title='Laskujen maksu viivästyy'):
    return {'category': 'Kotimaa', 'title': title, 'summary': '', 'paragraphs': [{'text': text, 'source_ids': ['A']}]}


class Basware(unittest.TestCase):
    def test_only_stories_about_this_breach_carry_the_list(self):
        yes = [draft('Tietomurto kohdistui Baswareen.'),
               draft('Ostolaskujen käsittely viivästyy tietomurron vuoksi.'),
               draft('Ostolaskujärjestelmän toimittajalla on havaittu tietoturvapoikkeama.')]
        no = [draft('Ostolaskujen käsittely viivästyy vuodenvaihteessa.'),
              draft('Kunta3D-palvelussa on havaittu tietoturvaloukkaus.')]
        for story in yes:
            self.assertTrue(basware.matches({'created_at': DAY}, None, story))
            self.assertFalse(basware.matches({'created_at': '2026-11-28T11:04:00+00:00'}, None, story))
        for story in no:
            self.assertFalse(basware.matches({'created_at': DAY}, None, story))

    def test_the_list_stands_first_under_the_story_and_nowhere_else(self):
        body = site.article_context_html({'id': 'x', 'created_at': DAY}, draft('Murto kohdistui Baswareen.'), [])
        self.assertEqual(body.count('<aside'), 1)
        self.assertEqual(body.count('id="baswaren-tietomurto"'), 1)
        self.assertLess(body.index('Koskeeko Baswaren'), body.index('Heinola'))
        self.assertEqual(site.article_context_html({'id': 'x', 'created_at': DAY}, draft('Kirjasto avautuu.'), []), '')

    def test_rows_are_dated_sourced_and_real(self):
        value = basware.data()
        towns = {row['kunta'] for row in kunnallisvero.load_data()}
        rows = [row for group in value['groups'] for row in group['rows']]
        self.assertEqual(len({r['name'] for r in rows}), len(rows))
        self.assertTrue(all(r['name'] in towns for r in value['groups'][0]['rows']))
        for group in value['groups'][:2]:
            names = [r['name'] for r in group['rows']]
            self.assertEqual(names, sorted(names))
        for row in rows:
            self.assertTrue(row['url'].startswith('https://'))
            if row.get('date'):
                self.assertLessEqual(value['from'], row['date'])
                self.assertLessEqual(date.fromisoformat(row['date']), date.fromisoformat(value['checked']))
            if 'kaleva.fi' in row['url']:
                self.assertIn('Kalevan mukaan', row['text'])
        text = re.sub(r'<[^>]+>', ' ', ' '.join(basware.blocks()))
        self.assertNotIn('  .', text)
        self.assertNotIn('\u00ad', text)
