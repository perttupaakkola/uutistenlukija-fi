"""21 Dec 2026: STT Info releases from public bodies that first appeared after the
14 Dec issuer review were all refused with 'Unverified STT Info public issuer'
(seven stories dropped 16-21 Dec). The issuers were reviewed and added; a refusal
must now name the issuer and its ID so the monitor can flag a new one at once.
The fixtures are real captured release pages (gzipped)."""
import gzip
import json
import re
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from news_mvp import source_policy
from news_mvp.official_additional import _sttinfo_parts, policy, press_wire_publisher_allowed

DIR = Path(__file__).parent / 'fixtures' / 'official_sources' / 'sttinfo_issuers_20261221'
CASES = {
    '72610524': ('69821609', 'Pohjanmaan elinvoimakeskus'),
    '72610208': ('69818616', 'Valtiokonttori'),
    '72607769': ('69817172', 'Jyväskylän yliopisto'),
    '72608250': ('69819221', 'Keski-Uudenmaan hyvinvointialue (Keusote)'),
    '72602794': ('69819791', 'Vaasan yliopisto'),
    '72601573': ('60590288', 'Helsingin kaupunki, kaupunginkanslia'),
    '72614938': ('69820042', 'Ilmatieteen laitos'),  # refused 22 Dec 2026
}


def load(release):
    raw = gzip.decompress((DIR / f'{release}.html.gz').read_bytes())
    canonical = re.search(rb'rel="canonical" href="([^"]+)"', raw).group(1).decode().replace('&amp;', '&')
    url = re.sub(r'publisherId=\d+&', '', canonical)
    stamp = re.search(rb'(\d\d\.\d\d\.\d{4} \d\d:\d\d:\d\d) EET', raw).group(1).decode()
    published = datetime.strptime(stamp, '%d.%m.%Y %H:%M:%S').replace(tzinfo=timezone(timedelta(hours=2)))
    return raw, url, published + timedelta(hours=1)


class NewSTTInfoIssuerTests(unittest.TestCase):
    def test_real_releases_from_reviewed_public_bodies_are_admitted(self):
        for release, (issuer_id, name) in CASES.items():
            with self.subTest(release=release):
                self.assertEqual(source_policy.PUBLIC_ISSUERS.get(issuer_id), name)
                raw, url, now = load(release)
                fields, _page, publisher, _reason = _sttinfo_parts(raw, url, now)
                self.assertEqual(publisher, name)
                self.assertEqual(fields['sttinfo_publisher_id'], issuer_id)
                self.assertEqual(fields['publisher'], name + ' / STT Info')

    def test_unlisted_issuer_refusal_names_issuer_and_id(self):
        raw, url, now = load('72610208')
        raw = raw.replace(b'publisherId=69818616', b'publisherId=100')
        with self.assertRaisesRegex(ValueError, r'^Unverified STT Info public issuer: Valtiokonttori \(100\)$'):
            _sttinfo_parts(raw, url, now)

    def test_id_must_still_match_the_reviewed_name(self):
        # Another reviewed issuer's ID on this page is still refused.
        raw, url, now = load('72610208')
        raw = raw.replace(b'publisherId=69818616', b'publisherId=69817172')
        with self.assertRaisesRegex(ValueError, 'Unverified STT Info public issuer'):
            _sttinfo_parts(raw, url, now)

    def test_every_directory_newsroom_passing_the_name_rule_has_a_decision(self):
        # 22 Dec 2026: the third body in two days lost its first release because the list
        # grew one refusal at a time. The whole distributor directory is reviewed now.
        names = json.loads((DIR.parent / 'sttinfo_directory_20261222.json').read_text())
        self.assertGreater(len(names), 70)
        spec = policy()['providers']['sttinfo']
        for issuer_id, name in names.items():
            with self.subTest(name=name):
                self.assertTrue(press_wire_publisher_allowed(name, spec)[0])
                self.assertEqual((source_policy.PUBLIC_ISSUERS.get(issuer_id) == name)
                                 + (source_policy.HELD_ISSUERS.get(issuer_id) == name), 1)

    def test_held_issuer_is_refused_as_a_decision(self):
        self.assertFalse(set(source_policy.HELD_ISSUERS) & set(source_policy.PUBLIC_ISSUERS))
        issuer_id, name = next(iter(source_policy.HELD_ISSUERS.items()))
        url = 'https://www.sttinfo.fi/tiedote/1/x?lang=fi'
        with self.assertRaisesRegex(ValueError, '^Held STT Info issuer: '):
            source_policy.sttinfo_id(url + '&publisherId=' + issuer_id, url, name)


if __name__ == '__main__':
    unittest.main()
