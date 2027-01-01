"""From 14 to 25 December 2026 the story picker held every police release, because the words of any
crime report also mark allegations. Real releases: serious local events are picked again; children,
sexual and family violence, possible suicides and routine patrol summaries are not.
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
                       / 'police_events_2026.json').read_text())


def packet(source, provider='poliisi-oulu'):
    key = 'url:' + source['url']
    return {'sources': [source], 'fixture': False, 'story_key': key,
            'publication_basis': {'policy': 'official-text-v1', 'provider': provider,
                                  'source_sha256': digest(source['text']),
                                  'source_fields_sha256': digest(source), 'story_key': key}}


def decide(source, provider='poliisi-oulu'):
    return consequence.assess(packet(source, provider), timestamp(source['published_at']) + timedelta(hours=3))


class PoliceSelectionTests(unittest.TestCase):
    def test_serious_local_events_are_picked(self):
        for source in RELEASES['pick']:
            with self.subTest(source['title']):
                recipe = {'url': source['url'], 'provider': 'poliisi-oulu', '_headline': source['title']}
                self.assertEqual(selection.headline_hold(recipe), '')
                self.assertGreaterEqual(consequence.preview(recipe), 4)
                self.assertTrue(decide(source).eligible)

    def test_protected_and_routine_releases_are_not_picked(self):
        for source in RELEASES['hold']:
            with self.subTest(source['title']):
                self.assertFalse(decide(source).eligible)

    def test_a_crash_is_judged_by_its_text_not_by_its_headline(self):
        title = 'Liikenneonnettomuus Nakkilassa'
        self.assertEqual(consequence.police_event(title), 'event')  # opened
        self.assertEqual(consequence.police_event(title, 'Kuljettaja menehtyi onnettomuudessa.'), 'grave')
        self.assertEqual(consequence.police_event(title, 'Yksi ihminen loukkaantui vakavasti.'), 'event')
        for text in ('Kukaan ei loukkaantunut vakavasti.', 'Peltivahingoilta ei vältytty.',
                     'Vakavilta loukkaantumisilta vältyttiin.', 'Onnettomuudessa menehtyi kaksi nuorta.'):
            self.assertEqual(consequence.police_event(title, text), '', text)

    def test_a_child_or_family_in_the_text_overrides_the_headline(self):
        source = RELEASES['pick'][3]
        for words in ('Autossa oli 12-vuotias lapsi.', 'Epäilty on uhrin puoliso.', 'Uhri oli alaikäinen.'):
            changed = dict(source, text=source['text'] + '\n' + words)
            self.assertEqual(consequence.police_event(changed['title'], changed['text']), '', words)
            self.assertFalse(decide(changed).eligible, words)

    def test_other_publishers_keep_the_allegation_hold(self):
        self.assertEqual(decide(RELEASES['pick'][4], 'kuopio').rejection, 'sensitive-or-unverified')

    def test_state_incident_still_ranks_first(self):
        self.assertLess(max(decide(source).total for source in RELEASES['pick']), 8)

    def test_at_most_two_police_stories_in_a_day(self):
        now = datetime(2026, 12, 25, 12, tzinfo=timezone.utc)
        db = sqlite3.connect(':memory:')
        self.addCleanup(db.close)
        db.execute('CREATE TABLE jobs (created_at TEXT, packet TEXT)')
        store = SimpleNamespace(db=db)
        story = packet(RELEASES['pick'][0])

        def add(hours, value):
            db.execute('INSERT INTO jobs VALUES (?,?)', ((now - timedelta(hours=hours)).isoformat(), json.dumps(value)))
        add(30, story), add(5, story), add(2, packet(RELEASES['pick'][0], 'kuopio'))
        self.assertTrue(selection.available_today(store, 'police', story, now.timestamp()))
        add(1, story)
        self.assertFalse(selection.available_today(store, 'police', story, now.timestamp()))
        self.assertTrue(selection.available_today(store, 'police', packet(RELEASES['pick'][0], 'kuopio'), now.timestamp()))


if __name__ == '__main__':
    unittest.main()
