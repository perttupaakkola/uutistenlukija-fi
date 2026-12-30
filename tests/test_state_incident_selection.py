"""On 23 Dec 2026 the government reported that the Air Force had shot down an aircraft over
Pyhäjärvi. The story picker dropped it unread: "Epäilty alueloukkaus" counted as an allegation
against a person, and no rule recognised a national security incident. Real releases as read.
"""
import json
import unittest
from pathlib import Path

from news_mvp import consequence, continuations, editions, official, selection, story_recommendations
from news_mvp.editorial import digest, timestamp

RELEASES = json.loads((Path(__file__).parent / 'fixtures' / 'official_sources'
                       / 'state_incidents_2026.json').read_text())


# The same Russian aircraft off Porvoo, told by the ministry (published 26 Dec) and the Border Guard.
AN124 = json.loads((Path(__file__).parent / 'fixtures' / 'official_sources'
                    / 'same_incident_two_sources_20261226.json').read_text())


def packet(provider, source):
    key = 'url:' + source['url']
    return {'sources': [source], 'fixture': False, 'story_key': key,
            'publication_basis': {'policy': 'official-text-v1', 'provider': provider,
                                  'source_sha256': digest(source['text']),
                                  'source_fields_sha256': digest(source), 'story_key': key}}


class Rows:
    """The one query selection.inventory() makes."""
    def __init__(self, *rows):
        self.db, self.rows = self, rows

    def execute(self, *_):
        return self.rows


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

    def test_every_inflection_of_a_suspected_violation_accuses_nobody(self):
        """26 Dec 2026, 11:41 UTC: held for "vastaavankaltaisia epäiltyjä alueloukkauksia"."""
        for text in ('Samalla alueella on tutkittu epäiltyjä alueloukkauksia myös aiemmin',
                     'Rajavartiolaitos tutkii 23.12.2026 tapahtunutta epäiltyä alueloukkausta',
                     'Hyökkäys oli epäilty drooni-isku',
                     'Epäillyt alueloukkaukset lisääntyivät', 'Tutkinta epäillyistä ilmatilan loukkauksista',
                     'Epäily alueloukkauksesta Suomenlahdella', 'Epäillyissä alueloukkauksissa oli kyse koneista',
                     'Epäil\u00adtyjä alue\u00adlouk\u00adkauk\u00adsia tutkitaan',
                     'Rajavartiolaitos epäilee venäläisen sotilaskoneen loukanneen Suomen ilmatilaa'):
            self.assertEqual(consequence.hold(text), '', text)
        for text in ('Epäillyt drooni-iskusta vangittiin', 'Poliisi etsii epäiltyä drooni-iskusta',
                     'Epäillyn drooni-iskun tekijä vangittiin', 'Epäilty ilmatilan loukkauksesta on kuultu',
                     'Rajavartiolaitos epäilee miehen loukanneen Suomen ilmatilaa'):
            self.assertEqual(consequence.hold(text), 'sensitive-or-unverified', text)

    def test_one_incident_from_two_authorities_is_one_story(self):
        now = timestamp('2026-12-26T11:41:43Z')
        first, second = packet('valtioneuvosto', AN124['valtioneuvosto']), packet('epressi', AN124['epressi'])
        for item in (first, second):  # whichever is read first is picked at once
            decision = consequence.assess(item, now)
            self.assertEqual((decision.rejection, decision.total, decision.eligible), ('', 8, True))

        def events(status, publication):
            return selection.inventory(Rows((json.dumps(first), first['sources'][0]['url'], first['story_key'],
                                             status, publication)))[1]
        for state in (('rendered', 'deployed'), ('ready', None), ('approved', None)):
            self.assertEqual(consequence.assess(second, now, events(*state)).rejection, 'duplicate-event', state)
        for state in (('rejected', None), ('failed', None), ('rendered', 'failed')):
            self.assertTrue(consequence.assess(second, now, events(*state)).eligible, state)

    def test_news_about_a_told_incident_is_a_new_story(self):
        now, source = timestamp('2026-12-26T12:00:00Z'), AN124['epressi']
        events = {consequence.event_key(packet('valtioneuvosto', AN124['valtioneuvosto']))}
        for change in ({'text': source['text'] + '\nTutkinnassa selvisi, että kone oli eksynyt.'},
                       {'text': source['text'].replace('25.12.2026', '26.12.2026')},
                       {'text': source['text'].replace('Porvoon', 'Hangon')},
                       {'published_at': '2026-12-29T10:00:00+02:00'}):
            changed = dict(source, **change)
            self.assertNotEqual(changed, source)
            self.assertEqual(consequence.assess(packet('epressi', changed), now, events).rejection, '', change)
        for source in RELEASES.values():  # the missile of 23 Dec: every release told something new
            self.assertIsNone(consequence.incident_key(source), source['title'])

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

    def test_the_source_tells_the_event_when_the_headline_has_no_known_word(self):
        """30 Dec 2026: the story of Russia admitting the missile led to a car chase and a town's invoices."""
        now = {'title': 'TP-UTVA käsitteli venäläisen risteilyohjuksen tapausta sekä Kuuban tilannetta',
               'text': 'Puhelussa Venäjä myönsi vastuunsa.', 'url': 'https://valtioneuvosto.fi/-/a'}
        breach = {'title': 'Tietomurto koski kaupungin laskuja', 'text': 'Tietoja on päätynyt ulkopuolisten haltuun.',
                  'url': 'https://www.sttinfo.fi/tiedote/1/a'}
        def article(ident, day, title, source):
            return ({'id': ident, 'created_at': f'2026-{day}T08:00:00+00:00'},
                    {'sources': [source], 'publication_basis': {'provider': 'x'}},
                    {'title': title, 'category': 'Kotimaa'}, None)
        rows = [article('admits', '12-30', 'Presidentti: Venäjä myönsi vastuunsa risteilyohjuksesta', now),
                article('chase', '12-28', 'Huittisten liikennepaon epäilty myönsi epäillyt rikokset',
                        {'title': 'Epäilty myönsi', 'text': '', 'url': 'https://poliisi.fi/-/b'}),
                article('missile', '12-25', 'Suomen aluetta loukkasi todennäköisesti venäläisohjus', RELEASES['missile']),
                article('old', '11-20', 'Kohde ammuttiin alas', RELEASES['missile']),
                article('lahti', '12-29', 'Lahden laskutietoja on voinut vuotaa', breach),
                article('stadium', '12-28', 'Lahden stadionin kaava etenee', {'title': 'Kaava', 'text': '', 'url': 'https://lahti.fi/c'}),
                article('imatra', '12-24', 'Imatran laskuista vietiin tietoja', breach)]
        subjects = {job['id']: continuations.subject(packet, draft) for job, packet, draft, _ in rows}
        def first(ident):
            job, packet, draft, _ = next(row for row in rows if row[0]['id'] == ident)
            return [pick[2]['id'] for pick in story_recommendations.rank(
                job, packet, draft, rows, subjects, lambda item: item['title'])]
        self.assertEqual(first('admits')[0], 'missile')
        self.assertEqual(first('lahti')[:2], ['imatra', 'stadium'])
        self.assertEqual(first('stadium'), ['missile', 'imatra', 'old'])  # no event of its own: desk order, newest first
        self.assertEqual(continuations.subject({}, {'title': 'Kaava etenee'}).issues, frozenset())

    def test_a_named_incident_needs_no_known_verb(self):
        self.assertTrue(consequence.state_incident('Mahdollinen ilmatilaloukkaus Torniossa', 'Asiaa selvitellään.'))
        for title in ('Yhtenäinen vastaus Venäjän ilmatilaloukkauksiin', 'Alueloukkaukset ja kansainvälinen oikeus',
                      'Drooni-iskujen torjunta kaupungeissa'):
            self.assertFalse(consequence.state_incident(title, 'Asiasta keskusteltiin.'), title)

    def test_policy_and_exercises_are_not_incidents(self):
        for title in ('Hallituksen esitys: alueloukkauksiin voidaan puuttua nopeammin',
                      'Harjoituksessa torjuttiin drooni-isku', 'Harjoitus: ohjus ammutaan alas Lohtajalla',
                      'Puolustusministeri Häkkänen: Suomi liittyy Naton integroituun ilma- ja ohjuspuolustukseen', 'Lausuntokierros alueloukkauksista',
                      'Selvityshenkilö laatimaan toimenpidesuositukset Suomen droonialan kehittämiseksi'):
            self.assertFalse(consequence.state_incident(title, 'Ilmavoimat havaitsi kohteen.'), title)


if __name__ == '__main__':
    unittest.main()
