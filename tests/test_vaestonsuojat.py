"""Public shelters by town: complete, sourced, and shown only under stories it belongs to."""
import html
import re
import unittest
from collections import Counter
from datetime import datetime

from news_mvp import kunnallisvero, site, utility_guides, vaestonsuojat

DAY = '2026-12-27T19:51:00+00:00'


def draft(text, category='Kotimaa'):
    return {'category': category, 'title': 'Uutinen', 'summary': '', 'paragraphs': [{'text': text, 'source_ids': ['A']}]}


class Shelters(unittest.TestCase):
    def setUp(self):
        self.value = vaestonsuojat.data()
        self.section = vaestonsuojat.section()

    def test_every_municipality_is_in_exactly_one_area(self):
        towns = Counter(k for a in self.value['alueet'] for k in a['kunnat'])
        self.assertEqual(set(towns), {r['kunta'] for r in kunnallisvero.load_data()})
        self.assertEqual(set(towns.values()), {1})
        self.assertEqual(len(self.value['alueet']), 23)  # 21 counties, Helsinki and Åland

    def test_each_area_has_a_shelter_town_or_a_source_for_none(self):
        area_of = {k: a['alue'] for a in self.value['alueet'] for k in a['kunnat']}
        with_shelter = {r['alue'] for r in self.value['kunnat']}
        for row in self.value['kunnat']:
            self.assertEqual(area_of[row['kunta']], row['alue'])
            self.assertTrue(row['url'].startswith('https://') and row['lahde'])
        for area in self.value['alueet']:
            # Kauniainen: the service map lists a public shelter although the rescue service says the area has none.
            if area['alue'] == 'Länsi-Uusimaa':
                self.assertIn('pelastuslaitoksen mukaan Länsi-Uudellamaalla ei ole', self.section)
            else:
                self.assertNotEqual(area['alue'] in with_shelter, 'ei_yleisia' in area, area['alue'])

    def test_counts_match_the_listed_places(self):
        for row in self.value['kunnat']:
            count = re.match(r'(\d+) suoja', row['teksti'])
            if count and len(row['paikat']) > 1:
                doubles = sum('kaksi suojaa' in p for p in row['paikat'])
                self.assertEqual(int(count[1]), len(row['paikat']) + doubles, row['kunta'])
        self.assertEqual(len(set(self.value['helsinki'])), 30)

    def test_a_town_with_a_shelter_is_never_listed_among_those_without(self):
        tail = html.unescape(self.section.split('Näissä kunnissa ei ole yleistä')[1])
        for row in self.value['kunnat']:
            self.assertNotRegex(tail.split('<p>Lista on koottu')[0].split('<ul>', 1)[1], rf"[ :>,]{row['kunta']}[,<]")
        self.assertIn('Seinäjoki', tail)

    def test_the_guide_says_go_inside_first_and_that_shelters_are_not_in_use(self):
        guide = next(g for g in utility_guides.guides(datetime.fromisoformat('2026-12-30T12:00:00+02:00'))
                     if g['path'] == vaestonsuojat.GUIDE)
        body = dict(guide['sections'])[vaestonsuojat.SECTION]
        self.assertIn(f'id="{vaestonsuojat.ANCHOR}"', body)
        self.assertLess(body.index('Mene heti sisälle'), body.index('Yleiset väestönsuojat ja niiden osoitteet'))
        self.assertIn('eikä väestönsuojia ole tarve ottaa käyttöön', body)

    def test_only_domestic_missile_and_shelter_stories_carry_the_list(self):
        yes = draft('Pyhäjärvellä pudotetusta ohjuksesta on levinnyt sirpaleita.')
        self.assertTrue(vaestonsuojat.matches({'created_at': DAY}, yes))
        self.assertFalse(vaestonsuojat.matches({'created_at': '2026-11-27T19:51:00+00:00'}, yes))
        self.assertFalse(vaestonsuojat.matches({'created_at': DAY}, draft('Ohjus osui Kiovaan.', 'Ulkomaat')))
        self.assertFalse(vaestonsuojat.matches({'created_at': DAY}, draft('Kunta julkaisi uuden ohjeen.')))
        body = site.article_context_html({'id': 'x', 'created_at': DAY}, yes, [])
        self.assertEqual(body.count('id="vaestonsuojat"'), 1)
        self.assertIn(f'href="{vaestonsuojat.GUIDE}#{vaestonsuojat.ANCHOR}"', body)
        self.assertNotIn('\u00ad', body)


if __name__ == '__main__':
    unittest.main()
