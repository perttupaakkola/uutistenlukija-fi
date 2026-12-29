"""On 23-24 Dec 2026 the story picker turned down three public bodies' own breach releases.

It had no notion of a data breach, and it read Kuopio's advice "Jos epäilet väärinkäyttöä"
as an unproven allegation. The fixture holds real releases as our reader captured them,
Turku's without its contact list.
"""
import json
import unittest
from pathlib import Path

from news_mvp import consequence
from news_mvp.editorial import digest, timestamp

RELEASES = json.loads((Path(__file__).parent / 'fixtures' / 'official_sources'
                       / 'public_body_breaches_20261223.json').read_text())
THEFTS = json.loads((Path(__file__).parent / 'fixtures' / 'official_sources'
                     / 'public_body_data_theft_20261223.json').read_text())
NOW = timestamp('2026-12-24T07:15:00Z')


def packet(provider, source):
    key = 'url:' + source['url']
    return {'sources': [source], 'fixture': False, 'story_key': key,
            'publication_basis': {'policy': 'official-text-v1', 'provider': provider,
                                  'source_sha256': digest(source['text']),
                                  'source_fields_sha256': digest(source), 'story_key': key}}


def decide(provider, **changes):
    return consequence.assess(packet(provider, dict(RELEASES[provider], **changes)), NOW)


class BreachSelectionTests(unittest.TestCase):
    def test_leaked_personal_data_is_picked_ahead_of_ordinary_news(self):
        # Turku, 27 Nov: held for its warning about an 'epäilyttävä yhteydenotto'.
        for provider in ('kuopio', 'turku'):
            with self.subTest(provider):
                decision = decide(provider)
                self.assertEqual(decision.rejection, '')
                self.assertTrue(decision.eligible)
                self.assertEqual(decision.total, 7)

    def test_breach_that_stops_payments_is_picked(self):
        # Oulu, 10 Dec: services closed 'epäillyn tietomurron vuoksi', published before this picker.
        for provider in ('helsinki', 'sttinfo', 'oulu'):
            with self.subTest(provider):
                decision = decide(provider)
                self.assertTrue(decision.eligible)
                # None of them says that personal data leaked.
                self.assertEqual(decision.consequence,
                                 "A security breach interrupts a public body's service")

    def test_breach_headline_is_read_before_ordinary_ones(self):
        recipe = {'url': RELEASES['kuopio']['url'], 'provider': 'kuopio'}
        self.assertEqual(consequence.preview(dict(recipe, _headline=RELEASES['kuopio']['title'])), 4)
        self.assertEqual(consequence.preview(dict(recipe, _headline='Joulukonsertti torilla')), 1)

    def test_advice_to_the_reader_is_not_an_allegation(self):
        for text in ('Jos epäilet väärinkäyttöä, tee rikosilmoitus.', 'Jos epäilette huijausta, soittakaa.',
                     'Epäiletkö huijausta?', 'Jos saat epäilyttävän yhteydenoton, katkaise puhelu.',
                     'Palvelu on suljettu epäillyn tietomurron vuoksi.'):
            self.assertEqual(consequence.hold(text), '', text)

    def test_allegations_stay_held(self):
        for text in ('Poliisi epäilee miestä tietomurrosta', 'Miestä epäillään tietomurrosta',
                     'Epäilty tietomurrosta vangittiin', 'Epäillyn miehen puhelin', 'Epäilyt tietomurrosta', 'Poliisit epäilevät tietomurtoa'):
            self.assertEqual(consequence.hold(text), 'sensitive-or-unverified', text)

    def test_denied_leak_is_not_reported_as_exposed_data(self):
        body = ('Kaupungin järjestelmässä havaittiin tietoturvaloukkaus. '
                'Henkilötietoja ei ole vuotanut. Aineistot eivät ole vaarantuneet.')
        # Since 29 Dec the breach itself is still news; only the leak is denied.
        self.assertEqual(consequence.breach('Tietoturvaloukkaus kaupungin järjestelmässä', body), 'reported')

    def test_downloaded_personal_data_is_exposed_not_an_outage(self):
        # 25 Dec 07:34 UTC: Soite's release scored 5 as an outage and lost the slot to Helsinki's 5.
        for provider, source in THEFTS.items():
            with self.subTest(provider):
                decision = consequence.assess(packet(provider, source), NOW)
                self.assertTrue(decision.eligible)
                self.assertEqual(decision.pressure[1], 'Data already exposed')
                self.assertGreater(decision.total, decide('helsinki').total)

    def test_taken_data_needs_a_taker_and_a_plain_statement(self):
        title, start = 'Tietomurto kaupungin palvelussa', 'Palvelussa havaittiin tietomurto. '
        for sentence, expected in (
                ('Asiakkaiden henkilötiedot on varastettu.', 'exposed'),
                ('Murtautuja on kopioinut hen\u00adki\u00adlö\u00adtie\u00adto\u00adja.', 'exposed'),
                ('Murtautuja ei ole ladannut tietoja.', 'reported'),
                ('Jos olet ladannut lomakkeelta tietoja, vaihda salasana.', 'reported')):
            with self.subTest(sentence):
                self.assertEqual(consequence.breach(title, start + sentence), expected)

    def test_guidance_exercises_and_old_events_are_not_breaches(self):
        for title, body in (
                ('Kaupunki harjoitteli tietomurron varalta: harjoitus onnistui',
                 'Harjoituksessa kuviteltiin tietomurto, jossa asiakkaiden tietoja oli päätynyt vääriin käsiin.'),
                ('Näin suojaudut tietomurrolta', 'Vaihda salasana säännöllisesti.'),
                ('Uusi tietojärjestelmä käyttöön keväällä',
                 'Järjestelmä on hetken pois käytöstä. ' + 'Palvelu uudistuu vaiheittain. ' * 40
                 + 'Vuonna 2020 havaittiin tietomurto.')):
            with self.subTest(title):
                self.assertEqual(consequence.breach(title, body), '')


if __name__ == '__main__':
    unittest.main()
