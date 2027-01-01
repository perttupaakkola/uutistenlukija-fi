"""29 Dec 2026: Varha's and Kuopio's own breach releases scored 0, the second time in a week.

The rule knew an event only by the wordings of the releases that had been seen, and called every
other wording no news. Here are real releases of public bodies since 2021: their own breaches are
news whatever verb they use; studies, exercises, guidance and rulings are not; a release that
points at a suspected employee stays held.
"""
import json
import sqlite3
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

from news_mvp import consequence, selection
from news_mvp.editorial import digest, timestamp

RELEASES = json.loads((Path(__file__).parent / 'fixtures' / 'official_sources'
                       / 'public_body_breaches_20261229.json').read_text())
NOW = timestamp('2026-12-29T20:33:44Z')


def packet(source, provider):
    key = 'url:' + source['url']
    return {'sources': [source], 'fixture': False, 'story_key': key,
            'publication_basis': {'policy': 'official-text-v1', 'provider': provider,
                                  'source_sha256': digest(source['text']),
                                  'source_fields_sha256': digest(source), 'story_key': key}}


def as_city_release(row):
    """An older release dressed as today's city page, so that only its words decide."""
    source = dict(RELEASES['captured']['kuopio'], title=row['title'], text=row['text'],
                  url='https://www.kuopio.fi/2026/12/29/' + row['url'].rsplit('/', 1)[1] + '/')
    return packet(source, 'kuopio')


class BreachAnyWordingTests(unittest.TestCase):
    def test_the_two_releases_turned_down_on_29_december_are_picked(self):
        for provider, total in (('sttinfo', 7), ('kuopio', 5)):
            with self.subTest(provider):
                decision = consequence.assess(packet(RELEASES['captured'][provider], provider), NOW)
                self.assertEqual((decision.rejection, decision.eligible, decision.total), ('', True, total))

    def test_public_bodies_own_breaches_are_news_whatever_the_wording(self):
        for row in RELEASES['pick']:
            with self.subTest(row['title']):
                self.assertEqual(consequence.breach(row['title'], row['text']), row['expect'])
                self.assertTrue(consequence.assess(as_city_release(row), NOW).eligible)
                self.assertEqual(selection.headline_hold({'title': row['title']}), '')

    def test_a_breach_in_the_headline_needs_no_known_verb(self):
        body = 'Kaupungin verkkopalvelussa on todettu tietomurto. Lisää kerrotaan, kun asiasta tiedetään enemmän.'
        decision = consequence.assess(as_city_release(
            {'title': 'Tietomurto kaupungin verkkopalvelussa', 'text': body, 'url': 'x/1'}), NOW)
        self.assertTrue(decision.eligible)
        self.assertEqual(decision.pressure[1], 'Security breach under investigation')

    def test_studies_exercises_guidance_and_rulings_are_not_breaches(self):
        for row in RELEASES['background']:
            with self.subTest(row['title']):
                self.assertEqual(consequence.breach(row['title'], row['text']), '')

    def test_a_release_that_points_at_a_person_stays_held(self):
        for row in RELEASES['accused']:
            with self.subTest(row['title']):
                self.assertEqual(consequence.assess(as_city_release(row), NOW).rejection, 'sensitive-or-unverified')
        for text in ('Poliisi epäilee miestä tietomurrosta', 'Työntekijää epäillään tietomurrosta',
                     'Epäilty tietomurrosta vangittiin', 'Miestä epäillään kaupungin tietomurrosta'):
            self.assertEqual(consequence.hold(text), 'sensitive-or-unverified', text)
            row = {'title': 'Tietomurto kaupungin palvelussa', 'text': 'Palvelussa havaittiin tietomurto. ' + text + '.',
                   'url': 'x/2'}
            self.assertEqual(consequence.assess(as_city_release(row), NOW).rejection, 'sensitive-or-unverified', text)

    def test_doubts_that_accuse_nobody_do_not_hold(self):
        for text in ('Hyvinvointialueella epäillään tietoturvaloukkausta', 'Etäyhteyspalvelussa tietomurtoepäily'):
            self.assertEqual(consequence.hold(text), '', text)

    def test_at_most_two_breach_stories_in_a_day(self):
        now = datetime(2026, 12, 29, 21, tzinfo=timezone.utc)
        db = sqlite3.connect(':memory:')
        self.addCleanup(db.close)
        db.execute('CREATE TABLE jobs (created_at TEXT, packet TEXT)')
        store = SimpleNamespace(db=db)
        story = packet(RELEASES['captured']['sttinfo'], 'sttinfo')
        other = as_city_release({'title': 'Luistelukoulut alkavat', 'text': 'Haku on auki.', 'url': 'x/3'})

        def add(hours, value):
            db.execute('INSERT INTO jobs VALUES (?,?)', ((now - timedelta(hours=hours)).isoformat(), json.dumps(value)))
        add(30, story), add(5, story), add(2, other)
        self.assertTrue(selection.available_today(store, 'breach', story, now.timestamp()))
        add(1, story)
        self.assertFalse(selection.available_today(store, 'breach', story, now.timestamp()))
        self.assertTrue(selection.available_today(store, 'breach', other, now.timestamp()))


if __name__ == '__main__':
    unittest.main()
