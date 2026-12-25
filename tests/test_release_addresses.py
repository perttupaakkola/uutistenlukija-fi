"""25 Dec 2026: releases were dropped unread because of a character in their address: a date with dots
(government, police) or the number of the day's second release (ECB). Real addresses from the live feeds."""
import gzip
import re
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

from news_mvp import official
from news_mvp.official_additional import source_fields

ECB = 'https://www.ecb.europa.eu//press/pr/date/2026/html/ecb.pr261221_1~3342f1c4a1.en.html'
RELEASES = {
    'valtioneuvosto': (
        'https://valtioneuvosto.fi/-/tp-utva-ssa-esilla-23.12.2026-tapahtunut-alueloukkaus',
        'https://valtioneuvosto.fi/-/eu-laajentaa-venaja-pakotteita-mittavalla-22.-pakotepaketilla',
        'https://valtioneuvosto.fi/-/1271139/sosiaali-ja-terveydenhuollon-valvontalain-muutokset-voimaan-1.1.2027'),
    'poliisi-helsinki': (
        'https://poliisi.fi/-/poliisiajoneuvo-liikennevahingossa-helsingissa-koskelantiella-06.10-aamuyolla',),
    'poliisi-ita-uusimaa': (
        'https://poliisi.fi/-/poliisi-pyytaa-silminnakijahavaintoja-hyvinkaalla-3.8.-tapahtuneeseen-tulipaloon',),
    'poliisi-lounais-suomi': ('https://poliisi.fi/-/taivassalo-haavoittunut-villisika.-varo',),
    'ecb': (ECB, 'https://www.ecb.europa.eu//press/pr/date/2026/html/ecb.pr261221~54ea4b183b.en.html'),
}
OTHER_PAGES = {
    'valtioneuvosto': ('https://valtioneuvosto.fi/-/..', 'https://valtioneuvosto.fi/-/../ajankohtaista',
                       'https://valtioneuvosto.fi/-/1410837/../../x'),
    'poliisi-helsinki': ('https://poliisi.fi/-/..', 'https://poliisi.fi/-/.well-known'),
    'ecb': ('https://www.ecb.europa.eu//press/key/date/2026/html/ecb.sp261209~e64049f200.en.html',
            'https://www.ecb.europa.eu//press/pr/date/2026/html/ecb.pr261221_~3342f1c4a1.en.html'),
}


class ReleaseAddresses(unittest.TestCase):
    def test_real_releases_are_read_and_other_pages_are_not(self):
        specs = official.policy()['providers']
        for provider, urls in RELEASES.items():
            for url in urls:
                self.assertTrue(re.fullmatch(specs[provider]['article_pattern'], url), url)
        for provider, urls in OTHER_PAGES.items():
            for url in urls:
                self.assertFalse(re.fullmatch(specs[provider]['article_pattern'], url), url)

    def test_the_missile_release_becomes_a_candidate(self):
        url = RELEASES['valtioneuvosto'][0]
        feed = ('<rss><channel><item><title>TP-UTVA:ssa esillä 23.12.2026 tapahtunut alueloukkaus</title><link>' + url +
                '</link><pubDate>Fri, 25 Dec 2026 10:44:00 GMT</pubDate></item></channel></rss>').encode()
        config = {'discovery': {'family': 'news-reviewed-v2', 'max_candidates': 5}}
        with patch.object(official, 'response', return_value=feed):
            rows = official.discover(config, now=datetime(2026, 12, 25, 19, tzinfo=timezone.utc),
                                     provider_only='valtioneuvosto')
        self.assertEqual([row['url'] for row in rows], [url])

    def test_second_ecb_release_of_a_day_is_read_and_its_date_still_checked(self):
        raw = gzip.decompress((Path(__file__).parent / 'fixtures' / 'official_sources' /
                               'ecb_second_release_20261221.html.gz').read_bytes())
        fields = source_fields(raw, 'ecb', ECB)
        self.assertTrue(fields['published_at'].startswith('2026-12-21'))
        self.assertIn('macroprudential', fields['title'])
        moved = ECB.replace('pr261221_1', 'pr261222_1')
        with self.assertRaisesRegex(ValueError, 'URL date mismatch'):
            source_fields(raw.replace(ECB.encode(), moved.encode()), 'ecb', moved)


if __name__ == '__main__':
    unittest.main()
