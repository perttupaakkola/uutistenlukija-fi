import json
import unittest
from pathlib import Path

from news_mvp.official_additional import (press_wire_body_key, press_wire_duplicate,
                                          press_wire_generic_title, press_wire_title_key)

FIXTURE = Path(__file__).parent / 'fixtures' / 'sttinfo_serial_bulletins.json'


class _Page:
    links = []


class SerialBulletinDedupeTests(unittest.TestCase):
    """20 Dec 2026: every new Keski-Suomen pelastuslaitos daily summary was dropped as a
    title duplicate of the one published on 1 Nov (same series title, different story)."""

    def setUp(self):
        self.data = json.loads(FIXTURE.read_text())
        old = self.data['published']
        self.excluded = {'title:' + press_wire_title_key(old['title']),
                         'body:' + press_wire_body_key(old['text'])}

    def test_real_serial_titles_are_generic(self):
        self.assertTrue(press_wire_generic_title(self.data['published']['title']))
        for item in self.data['new']:
            self.assertTrue(press_wire_generic_title(item['title']))
        for title in ('Pirkanmaan pelastuslaitos: tiedote', 'Onnettomuustiedote',
                      'Länsi- ja Keski-Uudenmaan pelastuslaitos onnettomuustiedote'):
            self.assertTrue(press_wire_generic_title(title), title)

    def test_specific_titles_are_not_generic(self):
        for title in ('Tie 12, Sastamala. Liikennetiedote onnettomuudesta.',
                      'Törkeä rattijuopumus Porissa',
                      'Kelan palveluihin tulee tarkistettu aikataulu',
                      'Uusi liikennetiedote'):
            self.assertFalse(press_wire_generic_title(title), title)

    def test_new_real_summaries_pass_the_duplicate_check(self):
        for item in self.data['new']:
            self.assertIsNone(press_wire_duplicate(item['title'], _Page(), self.excluded,
                                                   item['text']))

    def test_same_bulletin_text_is_still_a_duplicate(self):
        old = self.data['published']
        self.assertEqual(press_wire_duplicate(old['title'], _Page(), self.excluded,
                                              old['text']), 'duplicate bulletin text')

    def test_specific_titles_keep_title_similarity_check(self):
        excluded = {'title:' + press_wire_title_key('Törkeä rattijuopumus Porissa')}
        self.assertEqual(press_wire_duplicate('Törkeä rattijuopumus Porissa', _Page(),
                                              excluded, 'eri teksti'),
                         'duplicate title similarity')


if __name__ == '__main__':
    unittest.main()
