"""On 23 Dec 2026 the government reported that the Air Force had shot down an aircraft over
Pyhäjärvi. The story picker dropped it unread: "Epäilty alueloukkaus" counted as an allegation
against a person, and no rule recognised a national security incident. Real releases as read.
"""
import json
import unittest
from pathlib import Path

from news_mvp import consequence, continuations, editions, official, selection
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

    def test_a_date_in_the_address_does_not_hide_a_release(self):
        """Liferay keeps dots in addresses. On 25 Dec 2026 "TP-UTVA:ssa esillä 23.12.2026 ..." (the
        missile was Russian) was dropped unread, like every release with a date in its title."""
        providers = official.policy()['providers']
        for provider, address in (
                ('valtioneuvosto', 'https://valtioneuvosto.fi/-/tp-utva-ssa-esilla-23.12.2026-tapahtunut-alueloukkaus'),
                ('valtioneuvosto', 'https://valtioneuvosto.fi/-/1410837/metsakatoasetusta-taydentava-laki-voimaan-30.12'),
                ('poliisi-sisa-suomi', 'https://poliisi.fi/-/tampereen-epilassa-20.9.2026-tapahtuneen-liikenneonnettomuuden-jatkotiedote'),
                ('poliisi-oulu', 'https://poliisi.fi/-/jatkotiedote-oulussa-4.12-tapahtuneeseen-liikenneonnettomuuteen-liittyen')):
            self.assertRegex(address, '^(?:' + providers[provider]['article_pattern'] + ')$')
        for provider, address in (('valtioneuvosto', 'https://valtioneuvosto.fi/-/../ajankohtaista'),
                                  ('valtioneuvosto', 'https://valtioneuvosto.fi/ajankohtaista'),
                                  ('poliisi-oulu', 'https://poliisi.fi/-/..'),
                                  ('poliisi-oulu', 'https://poliisi.fi/uutisarkisto')):
            self.assertNotRegex(address, '^(?:' + providers[provider]['article_pattern'] + ')$')

    def test_allegations_against_people_stay_held(self):
        for text in ('Miestä epäillään alueloukkauksen valmistelusta ja murhasta',
                     'Epäilty vangittiin drooni-iskusta', 'Epäillyn miehen drooni löytyi',
                     'Epäilty alueloukkaus, miestä epäillään vakoilusta',
                     'Poliisi epäilee miestä drooni-iskusta'):
            self.assertEqual(consequence.hold(text), 'sensitive-or-unverified', text)

    def test_an_incident_leads_the_front_page_over_a_mild_weather_advisory(self):
        """25 Dec 2026, 21.31: the lead was a yellow road-weather advisory for Monday."""
        def article(ident, created, title, source, provider):
            return ({'id': ident, 'created_at': created}, {'sources': [source],
                    'publication_basis': {'provider': provider}}, {'title': title}, None)
        advisory = {'title': 'Huono ajokeli: 16 aluetta', 'url': 'https://www.ilmatieteenlaitos.fi/varoitukset',
                    'text': 'Varoituksen taso: keltainen.', 'published_at': '2026-12-25T18:00:00+00:00'}
        rows = [article('missile', '2026-12-25T19:23:56+00:00', 'Suomen aluetta loukkasi todennäköisesti venäläisohjus',
                        RELEASES['missile'], 'valtioneuvosto'),
                article('weather', '2026-12-25T18:01:35+00:00',
                        'Huonon ajokelin riski 16 alueella maanantaista tiistaihin', advisory, 'fmi-warnings')]
        for order in (rows, rows[::-1]):
            self.assertEqual(editions.choose(order, timestamp('2026-12-25T19:31:00+00:00'), 30).lead, 'missile')
        self.assertEqual(editions.choose(rows[1:], timestamp('2026-12-25T19:31:00+00:00'), 30).lead, 'weather')

    def test_reports_of_the_same_incident_recommend_each_other(self):
        reports = ['Suomen aluetta loukkasi todennäköisesti venäläisohjus',
                   'Ilmavoimat ampui alas kohteen, jonka alkuperää tutkitaan',
                   'Puolustusvoimat ampui alas ilma-aluksen Pyhäjärvellä',
                   'Pyhäjärvelle pudonnut ohjus räjäytettiin, alue yhä eristetty']
        subjects = [continuations.subject({}, {'title': title}) for title in reports]
        for left in subjects:
            for right in subjects:
                if left is not right:
                    self.assertEqual(continuations.score(left, right), 10, (left.title, right.title))
        for title in ('Suomi liittyy Naton ohjuspuolustukseen', 'Suomen ohjuspuolustus vahvistuu',
                      'Porin keskustaan lentokielto paraativiikonlopuksi', 'Huonon ajokelin riski 16 alueella'):
            self.assertNotIn('airspace', continuations.subject({}, {'title': title}).issues, title)

    def test_policy_and_exercises_are_not_incidents(self):
        for title in ('Hallituksen esitys: alueloukkauksiin voidaan puuttua nopeammin',
                      'Harjoituksessa torjuttiin drooni-isku', 'Harjoitus: ohjus ammutaan alas Lohtajalla',
                      'Puolustusministeri Häkkänen: Suomi liittyy Naton integroituun ilma- ja ohjuspuolustukseen', 'Lausuntokierros alueloukkauksista',
                      'Selvityshenkilö laatimaan toimenpidesuositukset Suomen droonialan kehittämiseksi'):
            self.assertFalse(consequence.state_incident(title, 'Ilmavoimat havaitsi kohteen.'), title)


if __name__ == '__main__':
    unittest.main()
