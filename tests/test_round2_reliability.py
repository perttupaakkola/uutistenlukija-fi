"""Round 2 offline regression tests for official intake reliability."""
import hashlib
import html
import json
import unittest
from datetime import datetime, timezone
from pathlib import Path

from news_mvp import official
from news_mvp.official_additional import (
    _espoo_fields,
    _normalize_title,
    press_wire_publisher_allowed,
    source_fields,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
FIXTURES = Path(__file__).parent / 'fixtures' / 'official_sources'
EPRESSI_FIXTURE = FIXTURES / 'epressi_release.html'
ESPOO_URL = (
    'https://www.espoo.fi/fi/uutiset/2026/12/'
    'tassu-palkinto-roda-rylle-ja-espoon-kaupungin-nuorisopalveluille'
)
EPRESSI_URL = (
    'https://www.epressi.com/tiedotteet/kaupungit-ja-kunnat/'
    'kaupunki-uudistaa-koulukuljetusten-aikatauluja.html'
)
NOW = datetime(2026, 10, 10, 20, 0, tzinfo=timezone.utc)
# Exact-byte guard: change it only together with a record under reviews/source-policy/.
# Last change: release-addresses-20261225.md (dots and same-day numbers in addresses).
PINNED_OFFICIAL_POLICY_SHA256 = 'e9fc7422bfd0526930aea9302d0f9da841f9ab0397ec0fac505bf0c215316674'


def espoo_page(*, og_title, h1_title, next_title,
               path='/fi/uutiset/2026/12/tassu-palkinto-roda-rylle-ja-espoon-kaupungin-nuorisopalveluille',
               published_ts=1797580800):
    payload = {
        'props': {
            'graphQLState': {
                'captured': {
                    'data': {
                        'News': {
                            'title': next_title,
                            'lead': (
                                'Tassu-palkinto myönnettiin Roda ry:lle ja Espoon kaupungin '
                                'nuorisopalveluille pitkäjänteisestä työstä nuorten hyvinvoinnin '
                                'ja turvallisen vapaa-ajan tukemiseksi eri puolilla Espoota. '
                                'Palkintoperusteluissa kiitettiin tiivistä yhteistyötä paikallisten '
                                'toimijoiden kanssa.'
                            ),
                            'content': [],
                            'meta': {
                                'path': path,
                                'publishedTime': published_ts,
                            },
                        }
                    }
                }
            }
        }
    }
    return (
        '<!doctype html><html><head>'
        f'<meta property="og:title" content="{html.escape(og_title, quote=True)}">'
        f'</head><body><main><h1>{html.escape(h1_title)}</h1></main>'
        f'<script id="__NEXT_DATA__" type="application/json">{json.dumps(payload, ensure_ascii=False)}</script>'
        '</body></html>'
    ).encode('utf-8')


class PressWirePublicBodiesTests(unittest.TestCase):
    def setUp(self):
        self.epressi_spec = official.policy()['providers']['epressi']
        self.sttinfo_spec = official.policy()['providers']['sttinfo']

    def test_accepts_bilingual_and_statutory_state_agencies(self):
        accepted = (
            'Rikosseuraamuslaitos (RISE) - Brottspåföljdsmyndigheten',
            'Rikosseuraamuslaitos (RISE) – Brottspåföljdsmyndigheten',
            'Brottspåföljdsmyndigheten - Rikosseuraamuslaitos (RISE)',
            'Rikosseuraamuslaitos',
            'Rikosseuraamuslaitos (RISE)',
            'Elinvoimakeskukset',
            'Elinvoimakeskukset - Livskraftscentralerna',
            'Livskraftscentralerna',
            'Pirkanmaan elinvoimakeskus',
            'Etelä-Suomen elinvoimakeskus',
            'Uudenmaan elinvoimakeskus – Nylands livskraftscentral',
            'Verohallinto - Skatteförvaltningen',
            'Tilastokeskus – Statistikcentralen',
            'Ilmatieteen laitos - Meteorologiska institutet',
            'Ruokavirasto / Livsmedelsverket',
            'Liikenne- ja viestintävirasto (Traficom) - Transport- och kommunikationsverket',
            'Terveyden ja hyvinvoinnin laitos (THL) – Institutet för hälsa och välfärd (THL)',
            'Turvallisuus- ja kemikaalivirasto (Tukes) - Säkerhets- och kemikalieverket',
            'Tukes - Säkerhets- och kemikalieverket',
            'Digi- ja väestötietovirasto - Myndigheten för digitalisering och befolkningsdata',
            'Sosiaali- ja terveysministeriö (STM) - Social- och hälsovårdsministeriet',
            'Poliisihallitus - Polisstyrelsen',
            'Valtiokonttori - Statskontoret',
            'Opetushallitus - Utbildningsstyrelsen',
            'Suomen ympäristökeskus - Finlands miljöcentral',
        )
        for publisher in accepted:
            for spec in (self.epressi_spec, self.sttinfo_spec):
                with self.subTest(publisher=publisher, provider=spec['publisher']):
                    allowed, _ = press_wire_publisher_allowed(publisher, spec)
                    self.assertTrue(allowed)

    def test_epressi_extraction_accepts_observed_public_bodies(self):
        base_page = EPRESSI_FIXTURE.read_bytes()
        for publisher in (
            'Rikosseuraamuslaitos (RISE) - Brottspåföljdsmyndigheten',
            'Elinvoimakeskukset',
            'Pirkanmaan elinvoimakeskus',
        ):
            with self.subTest(publisher=publisher):
                page = base_page.replace(b'Tampereen kaupunki', publisher.encode('utf-8'))
                fields = source_fields(page, 'epressi', EPRESSI_URL, NOW)
                self.assertEqual(fields['publisher'], publisher + ' / ePressi')

    def test_rejects_companies_parties_associations_and_spoofed_names(self):
        rejected = (
            ('Apetit Oyj', 'company'),
            ('SDP EDUSKUNTA', 'political party or politician feed'),
            ('Kierrätysteollisuus ry', 'association or foundation'),
            ('Ensi- ja turvakotien liitto', 'association or foundation'),
            ('Pääkaupunkiseudun Kaupunkiliikenne Oy', 'company'),
            ('Rikosseuraamuslaitos - Fake Oy', 'company'),
            ('Elinvoimakeskus ry', 'association or foundation'),
            ('Elinvoimakeskukset ry', 'association or foundation'),
            ('Elinvoimakeskukset Oy', 'company'),
            ('Elinvoimakeskukset - Fake', 'unknown publisher'),
            ('Rikosseuraamuslaitos (Fake) - Brottspåföljdsmyndigheten', 'unknown publisher'),
            ('Rikosseuraamuslaitos - Skatteförvaltningen', 'unknown publisher'),
            ('Uudenmaan elinvoimakeskus - Lapplands livskraftscentral', 'unknown publisher'),
            ('Satunnainen yhdistys - Förening', 'association or foundation'),
        )
        for publisher, expected_reason in rejected:
            with self.subTest(publisher=publisher):
                allowed, reason = press_wire_publisher_allowed(publisher, self.epressi_spec)
                self.assertFalse(allowed)
                self.assertEqual(reason, expected_reason)


class EspooTitleNormalizationTests(unittest.TestCase):
    def test_normalize_title_helper_collapses_benign_variants(self):
        a = 'Tassu\u2013palkinto\xa0”Roda\u00ad ry:lle”  ja  Espoon kaupungin nuorisopalveluille '
        b = 'Tassu-palkinto "Roda ry:lle" ja Espoon kaupungin nuorisopalveluille'
        self.assertEqual(_normalize_title(a), b)
        self.assertEqual(_normalize_title("Espoon\u2019 kaupungin\u2014uutinen"), "Espoon' kaupungin-uutinen")
        self.assertEqual(_normalize_title(None), '')

    def test_espoo_article_accepts_benign_whitespace_hyphen_and_punctuation_differences(self):
        clean_title = 'Tassu-palkinto Roda ry:lle ja Espoon kaupungin nuorisopalveluille'
        cases = (
            (
                'non-breaking space and soft hyphen',
                f'{clean_title} | Espoon kaupunki',
                'Tassu-palkinto\xa0Roda\u00ad ry:lle ja Espoon kaupungin nuorisopalveluille',
                'Tassu-palkinto  Roda ry:lle ja Espoon kaupungin nuorisopalveluille ',
            ),
            (
                'typographic dash and quotes',
                'Tassu-palkinto "Roda ry:lle" ja Espoon kaupungin nuorisopalveluille | Espoon kaupunki ',
                'Tassu\u2013palkinto \u201dRoda ry:lle\u201d ja Espoon kaupungin nuorisopalveluille',
                'Tassu\u2014palkinto \u201cRoda ry:lle\u201d ja Espoon kaupungin nuorisopalveluille',
            ),
            (
                'kicker prefix before h1 title',
                f'{clean_title} | Espoon kaupunki',
                f'Nuorisopalvelut {clean_title}',
                clean_title,
            ),
        )
        for label, og_title, h1_title, next_title in cases:
            with self.subTest(label=label):
                raw = espoo_page(og_title=og_title, h1_title=h1_title, next_title=next_title)
                fields = _espoo_fields(raw, ESPOO_URL)
                self.assertEqual(fields['id'], 'A')
                self.assertEqual(
                    fields['title'],
                    og_title.strip().removesuffix('| Espoon kaupunki').strip(),
                )
                self.assertGreaterEqual(len(fields['text']), 200)

    def test_espoo_article_still_rejects_genuinely_different_titles(self):
        clean_title = 'Tassu-palkinto Roda ry:lle ja Espoon kaupungin nuorisopalveluille'
        cases = (
            ('different h1', f'{clean_title} | Espoon kaupunki', 'Kokonaan toinen uutinen', clean_title),
            ('different next title', f'{clean_title} | Espoon kaupunki', clean_title, 'Kokonaan toinen uutinen'),
            ('truncated h1', f'{clean_title} | Espoon kaupunki', 'Espoon kaupungin nuorisopalveluille', clean_title),
            ('empty title', ' | Espoon kaupunki', '', ''),
        )
        for label, og_title, h1_title, next_title in cases:
            with self.subTest(label=label):
                raw = espoo_page(og_title=og_title, h1_title=h1_title, next_title=next_title)
                with self.assertRaisesRegex(ValueError, 'Article title mismatch/ambiguity'):
                    _espoo_fields(raw, ESPOO_URL)


class OfficialPolicyPinTests(unittest.TestCase):
    def test_finnish_official_policy_sha256_is_untouched(self):
        policy_bytes = (REPO_ROOT / 'sources' / 'finnish-official.json').read_bytes()
        self.assertEqual(hashlib.sha256(policy_bytes).hexdigest(), PINNED_OFFICIAL_POLICY_SHA256)


if __name__ == '__main__':
    unittest.main()
