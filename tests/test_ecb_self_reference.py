"""22 Dec 2026: the ECB page cache names the same page with '/press', '//press' or
'////press' while the feed links it with '//press'; the 17 Dec rate decision and a 21 Dec release were refused as
'Canonical article mismatch'. The fixture is the real refused page."""
import gzip
import unittest
from pathlib import Path

from news_mvp.official_additional import source_fields

RAW = gzip.decompress((Path(__file__).parent / 'fixtures' / 'official_sources' /
                       'ecb_cached_slashes_20261221.html.gz').read_bytes())
URL = 'https://www.ecb.europa.eu//press/pr/date/2026/html/ecb.pr261221~54ea4b183b.en.html'
OWN = URL.replace('.eu//press', '.eu////press').encode()


class ECBSelfReference(unittest.TestCase):
    def test_every_cached_slash_form_of_the_real_page_is_accepted(self):
        self.assertEqual(RAW.count(OWN), 2)
        fields = source_fields(RAW, 'ecb', URL)
        self.assertTrue(fields['published_at'].startswith('2026-12-21'))
        for form in ('/press', '//press'):
            raw = RAW.replace(OWN, URL.replace('//press', form).encode())
            self.assertTrue(source_fields(raw, 'ecb', URL) == fields)

    def test_another_release_or_disagreeing_tags_are_refused(self):
        for raw in (RAW.replace(OWN, OWN.replace(b'54ea4b183b', b'54ea4b183c')),
                    RAW.replace(OWN, OWN.replace(b'www.ecb.europa.eu', b'www.ecb.europa.eu.example.org')),
                    RAW.replace(OWN, URL.encode(), 1)):
            self.assertTrue(raw != RAW)
            with self.assertRaisesRegex(ValueError, 'Canonical article mismatch'):
                source_fields(raw, 'ecb', URL)


if __name__ == '__main__':
    unittest.main()
