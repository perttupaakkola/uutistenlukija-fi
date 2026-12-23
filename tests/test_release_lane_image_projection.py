"""Lexical acceleration must preserve every original image-grounding result."""
import json
from pathlib import Path
import re
import unittest
from unittest.mock import patch
from news_mvp import imagery


class ImageProjection(unittest.TestCase):
    def test_all_recorded_uncached_outputs_are_identical(self):
        fixture=json.loads((Path(__file__).parent/'fixtures/release_lane/image_projection.json').read_text())
        for row in fixture['terms']:
            with self.subTest(token=row['token']):
                self.assertEqual(imagery._english_term(row['token']),row['english'])
                self.assertEqual(imagery._semantic_english_term(row['token']),row['grounded'])
        for row in fixture['projections']:
            with self.subTest(text=row['text']):
                self.assertEqual(sorted(imagery._semantic_tokens(row['text'])),row['plain'])
                self.assertEqual(sorted(imagery._semantic_tokens(row['text'],preserve_people=True)),row['preserve_people'])

    def test_mutation_cannot_poison_a_later_grounding_check(self):
        original=imagery._semantic_tokens('wooden desk people',preserve_people=True)
        changed=imagery._semantic_tokens('wooden desk people',preserve_people=True)
        changed.clear()
        self.assertEqual(imagery._semantic_tokens('wooden desk people',preserve_people=True),original)
        self.assertIn('people',original)
        self.assertNotIn('people',imagery._semantic_tokens('wooden desk people'))

    def test_inplace_vocabulary_updates_and_regex_changes_are_seen(self):
        before=imagery._semantic_tokens('hallitus koulu kunta')
        with patch.dict(imagery._FI_EN,{'hallitus':'newmeaning'}), \
                patch.dict(imagery._GROUNDING_FI_EN,{'kunta':'anothermeaning'}):
            self.assertEqual(imagery._english_term('hallitus'),'newmeaning')
            self.assertEqual(imagery._semantic_english_term('kunta'),'anothermeaning')
            self.assertIn('newmeaning',imagery._semantic_tokens('hallitus koulu kunta'))
            self.assertIn('anothermeaning',imagery._semantic_tokens('hallitus koulu kunta'))
        self.assertEqual(imagery._semantic_tokens('hallitus koulu kunta'),before)
        with patch.object(imagery,'_TOKEN',re.compile('hallitus')):
            self.assertNotIn('school',imagery._semantic_tokens('hallitus koulu kunta'))
        self.assertIn('school',imagery._semantic_tokens('hallitus koulu kunta'))

    def test_image_decision_and_people_refusal_are_evaluated_after_warm_tokens(self):
        decision={'must_show':['wooden desk'],'must_avoid':['people']}
        evidence='wooden desk; no people'
        self.assertTrue(imagery.relevance_check(evidence,decision)['accepted'])
        self.assertFalse(imagery.relevance_check('people around a wooden desk',decision)['accepted'])
        decision['must_show']=['harmonica']
        self.assertFalse(imagery.relevance_check(evidence,decision)['accepted'])
