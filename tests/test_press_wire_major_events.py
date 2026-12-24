"""24 Dec 2026: each press wire opened one release per round, chosen by the clock alone.

Oma Häme's report of a breach that stopped its payments was one of 25 eligible releases and was
not opened in 27 hours. The Border Guard's report on the airspace incident would have been opened
and then scored 0, because the incident rule did not cover ePressi. Real feeds of that afternoon.
"""
import json
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from news_mvp import consequence, official
from news_mvp.editorial import digest, timestamp
from news_mvp.official_additional import (PressWireRejection, epressi_candidates,
                                          press_wire_pick, sttinfo_candidates)

FIXTURES = Path(__file__).parent / 'fixtures' / 'official_sources'
NOW = datetime(2026, 12, 24, 12, 30, tzinfo=timezone.utc)
STT = (FIXTURES / 'sttinfo_feed_20261224.xml').read_bytes()
EPRESSI = (FIXTURES / 'epressi_feed_20261224.xml').read_bytes()
BORDER_GUARD = json.loads((FIXTURES / 'border_guard_20261224.json').read_text())
OMA_HAME = 'https://www.sttinfo.fi/tiedote/72616534/oma-hameen-ostolaskujen-kasittelyssa-viivetta?lang=fi'
SOITE = ('https://www.epressi.com/tiedotteet/terveys/'
         'fimlabin-lomakepalvelun-tietomurto-koskee-mahdollisesti-yhta-soiten-asiakasta.html')


def opened(wire, provider, raw, now, excluded=()):
    """The release page a round opens; an empty page stops it right after the choice."""
    calls = []
    try:
        wire(raw, official.policy()['providers'][provider], now, set(excluded),
             lambda url, hosts: calls.append(url) or b'')
    except PressWireRejection as error:
        assert calls == [error.url]
    return calls


class PressWireMajorEventTests(unittest.TestCase):
    def rounds(self, count):
        return [NOW + timedelta(minutes=15 * i) for i in range(count)]

    def test_breach_named_only_in_the_summary_is_opened_in_every_round(self):
        for now in self.rounds(25):
            self.assertEqual(opened(sttinfo_candidates, 'sttinfo', STT, now), [OMA_HAME])

    def test_airspace_incident_comes_before_a_breach_then_the_breach(self):
        for now in self.rounds(20):
            self.assertEqual(opened(epressi_candidates, 'epressi', EPRESSI, now), [BORDER_GUARD['url']])
            self.assertEqual(opened(epressi_candidates, 'epressi', EPRESSI, now,
                                    [BORDER_GUARD['url']]), [SOITE])

    def test_ordinary_releases_still_take_turns_once_the_major_one_is_done(self):
        now = NOW - timedelta(hours=1)
        seen = {opened(sttinfo_candidates, 'sttinfo', STT, now + timedelta(minutes=15 * i),
                       [OMA_HAME])[0] for i in range(4)}
        self.assertEqual(len(seen), 4)

    def test_opened_major_release_is_collected_before_ordinary_ones(self):
        plain = {'url': OMA_HAME, 'provider': 'sttinfo'}
        self.assertEqual(consequence.preview(plain), 1)
        self.assertEqual(consequence.preview(dict(plain, _wire_rank=4)), 4)
        self.assertEqual(consequence.preview(dict(plain, _wire_rank=0)), 1)

    def test_allegations_advice_and_background_get_no_priority(self):
        for title in ('Epäilty tietomurrosta vangittiin', 'Miestä epäillään drooni-iskusta',
                      'Vinkit: näin varaudut tietomurtoon', 'Raportti: tietomurrot yleistyivät',
                      'Hallituksen esitys alueloukkauksista', 'Joulukonsertti torilla'):
            self.assertEqual(consequence.wire_rank(title), 0, title)
        self.assertEqual(consequence.wire_rank('Uusi palvelu', 'Palvelu auttaa torjumaan tietomurtoja.'), 0)
        self.assertEqual(press_wire_pick([('u', 'Joulukonsertti torilla', '')], NOW), ('u', 'Joulukonsertti torilla', 0))

    def test_border_guard_release_on_epressi_is_top_news(self):
        key = 'url:' + BORDER_GUARD['url']
        packet = {'sources': [BORDER_GUARD], 'fixture': False, 'story_key': key,
                  'publication_basis': {'policy': 'official-text-v1', 'provider': 'epressi',
                                        'source_sha256': digest(BORDER_GUARD['text']),
                                        'source_fields_sha256': digest(BORDER_GUARD), 'story_key': key}}
        decision = consequence.assess(packet, timestamp('2026-12-24T12:30:00Z'))
        self.assertEqual((decision.rejection, decision.total, decision.eligible), ('', 8, True))


if __name__ == '__main__':
    unittest.main()
