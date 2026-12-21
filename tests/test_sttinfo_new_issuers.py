"""21 Dec 2026: STT Info releases from public bodies that first appeared after the
14 Dec issuer review were all refused with 'Unverified STT Info public issuer'
(seven stories dropped 16-21 Dec). The issuers were reviewed and added; a refusal
must now name the issuer and its ID so the monitor can flag a new one at once.
The fixtures are real captured release pages (gzipped)."""
import gzip
import re
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from news_mvp import source_policy
from news_mvp.official_additional import _sttinfo_parts

DIR = Path(__file__).parent / 'fixtures' / 'official_sources' / 'sttinfo_issuers_20261221'
CASES = {
    '72610524': ('69821609', 'Pohjanmaan elinvoimakeskus'),
    '72610208': ('69818616', 'Valtiokonttori'),
    '72607769': ('69817172', 'Jyväskylän yliopisto'),
    '72608250': ('69819221', 'Keski-Uudenmaan hyvinvointialue (Keusote)'),
    '72602794': ('69819791', 'Vaasan yliopisto'),
    '72601573': ('60590288', 'Helsingin kaupunki, kaupunginkanslia'),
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


if __name__ == '__main__':
    unittest.main()
