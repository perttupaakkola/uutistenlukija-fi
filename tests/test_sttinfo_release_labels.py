"""Oma Häme labels its releases, board decisions included, 'Uutinen' instead of 'Tiedote'.
On 23 Dec 2026 its release about a data breach stopping invoice payments was refused as
'non-news'. The label is the issuer's own free wording, so the reader accepts the reviewed
release labels and names every other one. The fixture is the real page (contacts removed)."""
import unittest
from datetime import datetime, timezone
from pathlib import Path

from news_mvp.official_additional import _sttinfo_parts, source_fields

PAGE = (Path(__file__).parent / 'fixtures' / 'official_sources'
        / 'sttinfo_release_uutinen_label.html').read_bytes()
URL = ('https://www.sttinfo.fi/tiedote/72616534/'
       'oma-hameen-ostolaskujen-kasittelyssa-viivetta?lang=fi')
NOW = datetime(2026, 12, 23, 12, 0, tzinfo=timezone.utc)
LABEL = '<!-- -->Uutinen</p>'.encode()


def relabel(label):
    assert PAGE.count(LABEL) == 1
    return PAGE.replace(LABEL, ('<!-- -->' + label + '</p>').encode())


class STTInfoReleaseLabelTests(unittest.TestCase):
    def test_real_public_body_release_labelled_uutinen_is_read(self):
        fields = source_fields(PAGE, 'sttinfo', URL, NOW)
        self.assertEqual(fields['publisher'], 'Oma Häme / STT Info')
        self.assertEqual(fields['sttinfo_publisher_id'], '69820726')
        self.assertIn('tietoturvaloukkauksen', fields['text'])
        self.assertNotIn('Kanta-Hämeen keskussairaala nousi', fields['text'])

    def test_tiedote_label_still_reads_the_same_text(self):
        self.assertEqual(_sttinfo_parts(relabel('Tiedote'), URL, NOW)[0],
                         _sttinfo_parts(PAGE, URL, NOW)[0])

    def test_invitation_label_stays_refused_as_non_news(self):
        with self.assertRaisesRegex(ValueError, '^non-news STT Info item type: Kutsu$'):
            _sttinfo_parts(relabel('Kutsu'), URL, NOW)

    def test_unknown_label_is_refused_by_name_for_review(self):
        with self.assertRaisesRegex(ValueError, '^Unreviewed STT Info item type: Blogi$'):
            _sttinfo_parts(relabel('Blogi'), URL, NOW)

    def test_label_does_not_relax_the_other_checks(self):
        with self.assertRaisesRegex(ValueError, 'Unverified STT Info public issuer'):
            source_fields(PAGE.replace(b'69820726', b'100'), 'sttinfo', URL, NOW)


if __name__ == '__main__':
    unittest.main()
