"""On 23 Dec 2026 the government reported that the Air Force had shot down an aircraft over
Pyhäjärvi. The story picker dropped it unread: "Epäilty alueloukkaus" counted as an allegation
against a person, and no rule recognised a national security incident. Real releases as read.
"""
import json
import unittest
from pathlib import Path

from news_mvp import consequence, selection
from news_mvp.editorial import digest, timestamp

RELEASES = json.loads((Path(__file__).parent / 'fixtures' / 'official_sources'
                       / 'state_incidents_2026.json').read_text())


def decide(source):
    key = 'url:' + source['url']
    packet = {'sources': [source], 'fixture': False, 'story_key': key,
              'publication_basis': {'policy': 'official-text-v1', 'provider': 'valtioneuvosto',
                                    'source_sha256': digest(source['text']),
                                    'source_fields_sha256': digest(source), 'story_key': key}}
    return consequence.assess(packet, timestamp(source['published_at']))


class StateIncidentSelectionTests(unittest.TestCase):
    def test_real_incidents_are_picked_first(self):
        for name, source in RELEASES.items():
            with self.subTest(name):
                recipe = {'url': source['url'], 'provider': 'valtioneuvosto', '_headline': source['title']}
                self.assertEqual(selection.headline_hold(recipe), '')
                self.assertEqual(consequence.preview(recipe), 5)
                decision = decide(source)
                self.assertEqual(decision.rejection, '')
                self.assertEqual(decision.total, 8)
                self.assertTrue(decision.eligible)

    def test_allegations_against_people_stay_held(self):
        for text in ('Miestä epäillään alueloukkauksen valmistelusta ja murhasta',
                     'Epäilty vangittiin drooni-iskusta', 'Epäillyn miehen drooni löytyi',
                     'Epäilty alueloukkaus, miestä epäillään vakoilusta',
                     'Poliisi epäilee miestä drooni-iskusta'):
            self.assertEqual(consequence.hold(text), 'sensitive-or-unverified', text)

    def test_policy_and_exercises_are_not_incidents(self):
        for title in ('Hallituksen esitys: alueloukkauksiin voidaan puuttua nopeammin',
                      'Harjoituksessa torjuttiin drooni-isku', 'Lausuntokierros alueloukkauksista',
                      'Selvityshenkilö laatimaan toimenpidesuositukset Suomen droonialan kehittämiseksi'):
            self.assertFalse(consequence.state_incident(title, 'Ilmavoimat havaitsi kohteen.'), title)


if __name__ == '__main__':
    unittest.main()
