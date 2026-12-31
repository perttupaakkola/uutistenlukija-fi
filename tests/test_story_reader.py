"""A release that fits no word rule is read before it is dropped; the reader may add, never override."""
import sqlite3
import unittest
from datetime import datetime, timezone

from news_mvp import consequence, story_reader
from news_mvp.editorial import digest

NOW = datetime(2026, 12, 29, 9, 0, tzinfo=timezone.utc)
TITLE = 'Puolustusministeri Häkkänen: Suomi hankkii droonintorjuntatutkia'
BODY = ('Puolustusministeri Antti Häkkänen on valtuuttanut Puolustusvoimat hankkimaan miehittämättömien '
        'ilma-alusten torjuntaan käytettävän tutkajärjestelmän. Järjestelmän toimittaa alankomaalainen yritys.')
QUOTE = 'valtuuttanut Puolustusvoimat hankkimaan miehittämättömien ilma-alusten torjuntaan'


def packet(title=TITLE, body=BODY, provider='valtioneuvosto', name='a'):
    source = {'id': 'A', 'title': title, 'url': 'https://example.invalid/' + name, 'publisher': 'Ministeriö',
              'published_at': '2026-12-29T07:00:00+00:00', 'text': body}
    key = 'url:' + source['url']
    return {'sources': [source], 'fixture': False, 'story_key': key,
            'publication_basis': {'policy': 'official-text-v1', 'provider': provider, 'story_key': key,
                                  'source_sha256': digest(body), 'source_fields_sha256': digest(source)}}


def answer(n=1, **changes):
    return dict({'n': n, 'verdict': 'news', 'reach': 2, 'urgency': 1, 'usefulness': 1, 'status': 'new',
                 'sensitive': [], 'language': 'fi', 'already_told': False, 'quote': QUOTE, 'why': 'A purchase'}, **changes)


class Store:
    def __init__(self):
        self.db = sqlite3.connect(':memory:')


class Model:
    def __init__(self, *rows):
        self.rows, self.requests = list(rows), []

    def call(self, role, request):
        self.requests.append((role, request))
        return {'readings': self.rows}


def outcome(item, **changes):
    store = Store()
    story_reader.read(store, Model(answer(**changes)), [item], NOW.timestamp())
    return story_reader.apply(store, item, consequence.assess(item, NOW))


class StoryReaderTests(unittest.TestCase):
    def test_news_that_fits_no_word_rule_is_picked(self):
        item = packet()
        rules = consequence.assess(item, NOW)
        self.assertFalse(rules.eligible)
        self.assertTrue(story_reader.unread(item, rules))
        found = outcome(item)
        self.assertTrue(found.eligible)
        self.assertEqual(found.total, 5)

    def test_anything_short_of_clear_news_leaves_the_rules_decision(self):
        for changes in ({'verdict': 'not_news'}, {'verdict': 'unsure'}, {'already_told': True}, {'language': 'sv'},
                        {'status': 'over'}, {'status': 'background'}, {'sensitive': ['child']},
                        {'sensitive': ['accused_person']}, {'sensitive': ['a label nobody listed']},
                        {'reach': 1, 'urgency': 1}, {'reach': 0, 'urgency': 2, 'usefulness': 2},
                        {'usefulness': 0, 'urgency': 2}, {'quote': 'Tätä lausetta ei tiedotteessa ole lainkaan'},
                        {'quote': 'on'}):
            with self.subTest(changes):
                self.assertFalse(outcome(packet(), **changes).eligible)

    def test_holds_are_never_lifted(self):
        rules = consequence.assess(packet(), NOW)
        for reason in ('duplicate-event', 'expired-deadline', 'unverified-primary', 'expired-disruption'):
            held = story_reader.replace(rules, rejection=reason)
            self.assertFalse(story_reader.unread(packet(), held), reason)
        sensitive = story_reader.replace(rules, rejection='sensitive-or-unverified')
        self.assertTrue(story_reader.unread(packet(), sensitive))
        self.assertFalse(story_reader.unread(packet(provider='poliisi-oulu'), sensitive))
        self.assertFalse(story_reader.unread(packet(title='Miestä epäillään murhasta'), sensitive))
        self.assertFalse(story_reader.unread(packet(provider='fmi-warnings'), rules))

    def test_each_text_is_read_once_and_a_changed_text_again(self):
        store, model = Store(), Model(answer())
        self.assertEqual(story_reader.read(store, model, [packet(), packet()], 1000.0, ['Oma otsikko']), 1)
        self.assertEqual(model.requests[0][0], 'story_reader')
        self.assertEqual(model.requests[0][1]['already_published'], ['Oma otsikko'])
        self.assertEqual(story_reader.read(store, model, [packet()], 1100.0), 0)
        self.assertEqual(len(model.requests), 1)
        self.assertEqual(story_reader.read(store, model, [packet(body=BODY + ' Lisäys.')], 1200.0), 1)

    def test_one_bad_answer_does_not_cost_the_others_theirs(self):
        store = Store()
        items = [packet(name='a'), packet(body=BODY + ' Toinen.', name='b'), packet(body=BODY + ' Kolmas.', name='c')]
        with self.assertRaisesRegex(ValueError, '2 of 3'):
            story_reader.read(store, Model(answer(1), answer(2, reach=9)), items, 1000.0)
        self.assertIsNotNone(story_reader.reading(store, items[0]))
        self.assertIsNone(story_reader.reading(store, items[1]))
        self.assertIsNone(story_reader.reading(store, items[2]))

    def test_off_unless_switched_on(self):
        self.assertFalse(story_reader.enabled({}))
        self.assertFalse(story_reader.enabled({'story_reader': {'enabled': 'yes'}}))
        self.assertTrue(story_reader.enabled({'story_reader': {'enabled': True}}))


if __name__ == '__main__':
    unittest.main()
