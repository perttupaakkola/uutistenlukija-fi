"""An ePressi publisher nobody listed: a municipality's office is read, a company is not (31 Dec 2026)."""
import gzip
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from news_mvp import official, press_issuers
from news_mvp.official_additional import _epressi_parts, press_wire_publisher_allowed
from news_mvp.release_contract import verify_intake
from news_mvp.store import database

DIR = Path(__file__).parent / 'fixtures' / 'official_sources'
NOW = datetime(2026, 12, 30, 21, 0, tzinfo=timezone.utc)
BASE = 'https://www.epressi.com/tiedotteet/'
FAKE_JOBS = BASE + ('tyoelama/etela-hameen-tyollisyysalue-julkaisi-tyopaikkailmoituksen-jonka-'
                    'taustalla-ei-ollut-todellista-tyopaikkaa.html')


def page(name):
    raw = gzip.decompress((DIR / (name + '.html.gz')).read_bytes())
    return raw, raw.decode().split('rel="canonical" href="')[1].split('"')[0]


class EPressiIssuers(unittest.TestCase):
    def test_both_employment_areas_are_read_although_no_rule_knows_the_name(self):
        for name, publisher in (('epressi_employment_area_20261230', 'Etelä-Hämeen työllisyysalue'),
                                ('epressi_employment_area_20261229', 'Etelä-Karjalan työllisyysalue')):
            raw, url = page(name)
            fields, _, found, reason = _epressi_parts(raw, url, NOW)
            self.assertEqual((found, reason), (publisher, 'municipal office'))
            self.assertEqual(fields['publisher'], publisher + ' / ePressi')
            self.assertFalse(press_wire_publisher_allowed(publisher, provider='epressi')[0])

    def test_the_release_check_reaches_the_same_answer_from_the_stored_text(self):
        raw, url = page('epressi_employment_area_20261230')
        self.assertEqual(url, FAKE_JOBS)
        with tempfile.TemporaryDirectory() as temp:
            packet, _ = official.collect({'family': 'finnish-official', 'provider': 'epressi', 'url': url,
                                          '_source_raw': raw}, Path(temp), NOW)
            verify_intake(packet, Path(temp))
        source = packet['sources'][0]
        spec = official.policy()['providers']['epressi']
        self.assertTrue(press_wire_publisher_allowed('Etelä-Hämeen työllisyysalue', spec, provider='epressi',
                                                     text=source['text'])[0])

    def test_companies_stay_out_and_a_sender_filed_as_public_is_named(self):
        raw, url = page('epressi_viaplay_20261224')
        with self.assertRaises(ValueError) as error:
            _epressi_parts(raw, url, datetime(2026, 12, 24, 21, tzinfo=timezone.utc))
        self.assertEqual(str(error.exception), 'unknown publisher: Viaplay Group')
        raw, url = page('epressi_waste_company_20261230')
        with self.assertRaises(ValueError) as error:
            _epressi_parts(raw, url, NOW)  # reviewed and declined: no question left to ask
        self.assertEqual(str(error.exception), 'unknown publisher: Lounais-Suomen Jätehuolto')
        with self.assertRaises(ValueError) as error:
            _epressi_parts(raw.replace('Lounais-Suomen Jätehuolto'.encode(), 'Uusi Jätehuolto'.encode()), url, NOW)
        self.assertEqual(str(error.exception), 'unknown publisher: Uusi Jätehuolto (filed under public bodies)')

    def test_one_municipal_address_among_others_is_not_enough(self):
        office = press_issuers.municipal_office
        self.assertTrue(office('a.b@riihimaki.fi, c.d@edu.lahti.fi, huijari@gmail.com'))
        self.assertFalse(office('myynti@yritys.fi, a.b@riihimaki.fi'))
        self.assertFalse(office('a@notriihimaki.fi'))
        self.assertFalse(office('a@riihimaki.fi.example.com'))
        self.assertFalse(office('press@nokia.fi'))
        self.assertFalse(office(''))
        self.assertFalse(office(None))
        self.assertGreater(len(press_issuers.MUNICIPAL_DOMAINS), 295)

    def test_municipal_contacts_never_admit_a_company_association_or_party(self):
        for name in ('Riihimäen Yritys Oy', 'Riihimäen Seura ry', 'Riihimäen Kokoomus', 'Huoneistokeskus'):
            self.assertFalse(press_wire_publisher_allowed(name, provider='epressi', text='a@riihimaki.fi')[0], name)
        self.assertFalse(press_wire_publisher_allowed('Tuntematon', provider='sttinfo', text='a@riihimaki.fi')[0])

    def test_directory_review(self):
        for name in press_issuers.REVIEWED:
            self.assertTrue(press_wire_publisher_allowed(name, provider='epressi')[0], name)
            self.assertFalse(press_wire_publisher_allowed(name + ' Oy', provider='epressi')[0], name)
        for name in press_issuers.HELD:
            self.assertFalse(press_wire_publisher_allowed(name, provider='epressi')[0], name)

    def test_a_remembered_refusal_ends_when_the_publisher_is_listed(self):
        with tempfile.TemporaryDirectory() as temp, database(temp) as store:
            for n, name in enumerate(('Tietosuojavaltuutetun toimisto (filed under public bodies)', 'Viaplay Group')):
                store.record_collection_failure(BASE + f'talous/{n}.html', 'epressi',
                                                'rejected release: ValueError: unknown publisher: ' + name, 1000.0)
            self.assertEqual(store.collection_failure_urls(1001.0), {BASE + 'talous/1.html'})


if __name__ == '__main__':
    unittest.main()
