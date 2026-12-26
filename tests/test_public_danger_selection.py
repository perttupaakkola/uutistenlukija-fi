"""10-22 Dec 2026: Huittinen told a thousand residents in six releases to boil their tap water. The
story picker knew no such words and dropped every one. HSY, the water utility of 1.2 million people,
was refused as an unknown publisher, and the hard spaces in its headline would have stopped it next.
Real releases as read."""
import gzip
import json
import unittest
from datetime import datetime, timezone
from pathlib import Path

from news_mvp import consequence, source_policy
from news_mvp.editorial import digest, timestamp
from news_mvp.official_additional import _sttinfo_parts, press_wire_publisher_allowed

DIR = Path(__file__).parent / 'fixtures' / 'official_sources'
RELEASES = json.loads((DIR / 'public_dangers_2026.json').read_text())
WATER = {'huittinen_1210', 'huittinen_1212', 'huittinen_1216', 'huittinen_1222', 'kokkola_new', 'kokkola_chlorine'}
EMERGENCY = {'tammisaari_fire', 'lieto_bridge', 'suursuo_fire'}
RULINGS = {'kko_bank_scam', 'hao_railway'}


def decide(name, **changes):
    source = {**RELEASES[name]['source'], **changes}
    key = 'url:' + source['url']
    packet = {'sources': [source], 'fixture': False, 'story_key': key,
              'publication_basis': {'policy': 'official-text-v1', 'provider': RELEASES[name]['provider'],
                                    'source_sha256': digest(source['text']),
                                    'source_fields_sha256': digest(source), 'story_key': key}}
    return consequence.assess(packet, timestamp(source['published_at']))


class PublicDangerSelectionTests(unittest.TestCase):
    def test_real_releases_are_picked_or_left_out(self):
        for name, item in RELEASES.items():
            title, text = item['source']['title'], item['source']['text']
            with self.subTest(name):
                kind = consequence.public_danger(title, text)
                decision = decide(name)
                if name in WATER:
                    self.assertEqual((kind, decision.total, decision.eligible), ('water', 8, True))
                    self.assertEqual(consequence.wire_rank(title, text[:700]), 5)
                elif name == 'huittinen_1122_over':
                    self.assertEqual((kind, decision.total, decision.eligible), ('water-over', 6, True))
                elif name in EMERGENCY:
                    self.assertEqual((kind, decision.total, decision.eligible), ('emergency', 6, True))
                elif name in RULINGS:
                    self.assertEqual((kind, decision.total, decision.eligible), ('', 5, True))
                else:
                    self.assertEqual((kind, decision.eligible), ('', False))

    def test_a_suspected_well_accuses_nobody_but_a_suspected_person_does(self):
        self.assertEqual(consequence.hold(RELEASES['kokkola_new']['source']['text']), 'sensitive-or-unverified')
        self.assertEqual(decide('kokkola_new').rejection, '')
        for extra in ('Miestä epäillään kaivon saastuttamisesta.', 'Poliisi epäilee vesiaseman sabotaasia.',
                      'Tapausta tutkitaan rikoksena, jonka syyksi epäillään ilkivaltaa.'):
            text = RELEASES['kokkola_new']['source']['text'] + '\n' + extra
            self.assertEqual(decide('kokkola_new', text=text).rejection, 'sensitive-or-unverified', extra)

    def test_drills_advice_and_statistics_are_not_dangers(self):
        for title in ('Suuronnettomuusharjoitus Kotkassa tiistaina', 'Tulipalon ehkäisy kotona',
                      'Suomen juomavesiverkoston uusiminen kestäisi nykyvauhdilla 769 vuotta',
                      'Vesi- ja jätehuollon hinnat nousevat vuodelle 2027', 'Tulipalojen määrä väheni vuonna 2026',
                      'Työtapaturma johti syytteeseen', 'Onnettomuustutkintakeskus aloitti tutkinnan'):
            self.assertEqual(consequence.public_danger(title), '', title)

    def test_branded_public_bodies_are_admitted_by_exact_name_and_id(self):
        raw = gzip.decompress((DIR / 'sttinfo_hsy_water_20260428.html.gz').read_bytes())
        url = 'https://www.sttinfo.fi/tiedote/72001719/juomavesi-on-keitettava-pohjois-espoon-alueella?lang=fi'
        fields, _page, publisher, _reason = _sttinfo_parts(raw, url, datetime(2026, 4, 29, tzinfo=timezone.utc))
        self.assertEqual((publisher, fields['sttinfo_publisher_id']), ('HSY', '4346'))
        self.assertEqual(consequence.public_danger(fields['title'], fields['text']), 'water')
        self.assertEqual(len(source_policy.BRANDED_PUBLIC_ISSUERS), 12)
        for name in source_policy.BRANDED_PUBLIC_ISSUERS:
            self.assertTrue(press_wire_publisher_allowed(name)[0], name)
            self.assertFalse(press_wire_publisher_allowed(name + ' Oy')[0], name)
        self.assertFalse(press_wire_publisher_allowed('HSY', provider='epressi')[0])


if __name__ == '__main__':
    unittest.main()
