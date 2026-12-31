"""Oma Häme labels its releases, board decisions included, 'Uutinen' instead of 'Tiedote'.
On 23 Dec 2026 its release about a data breach stopping invoice payments was refused as
'non-news'. The label is the issuer's own free wording, so the reader accepts the reviewed
release labels and names every other one. The fixture is the real page (contacts removed)."""
import gzip
import json
import unittest
from datetime import datetime, timezone
from pathlib import Path

from news_mvp.official_additional import (_sttinfo_parts, press_wire_body_key,
                                          press_wire_duplicate, press_wire_title_key,
                                          source_fields)

FIXTURES = Path(__file__).parent / 'fixtures' / 'official_sources'
PAGE = (FIXTURES / 'sttinfo_release_uutinen_label.html').read_bytes()
URL = ('https://www.sttinfo.fi/tiedote/72616534/'
       'oma-hameen-ostolaskujen-kasittelyssa-viivetta?lang=fi')
NOW = datetime(2026, 12, 23, 12, 0, tzinfo=timezone.utc)
LABEL = '<!-- -->Uutinen</p>'.encode()


class NoLinks:
    links = []


def page(name):
    return gzip.decompress((FIXTURES / name).read_bytes())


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
        with self.assertRaisesRegex(
                ValueError, r'^Unreviewed STT Info item type: Artikkeli \(Oma Häme\)$'):
            _sttinfo_parts(relabel('Artikkeli'), URL, NOW)

    def test_blog_label_is_refused_as_non_news(self):
        with self.assertRaisesRegex(ValueError, '^non-news STT Info item type: Blogi$'):
            _sttinfo_parts(relabel('Blogi'), URL, NOW)

    def test_a_company_is_refused_as_a_company_whatever_its_label(self):
        # Real page of 30 Dec 2026: a car dealer's 'Artikkeli' raised a false public-body alert.
        with self.assertRaisesRegex(ValueError, '^company: Nelipyörä Oy$'):
            _sttinfo_parts(page('sttinfo_company_artikkeli_label.html.gz'),
                           'https://www.sttinfo.fi/tiedote/72621899/nama-automallit-nousivat-'
                           'ylitse-muiden-katso-nelipyoran-kysytyimmat-vaihtoautot-tana-vuonna'
                           '?lang=fi', datetime(2026, 12, 31, 6, 17, tzinfo=timezone.utc))

    def test_supreme_administrative_court_ruling_is_read(self):
        fields = source_fields(page('sttinfo_release_paatos_label.html.gz'), 'sttinfo',
                               'https://www.sttinfo.fi/tiedote/72604113/khon-ennakkopaatos-'
                               'joka-koskee-ulkomaalaisasiaa?lang=fi',
                               datetime(2026, 12, 21, 9, 0, tzinfo=timezone.utc))
        self.assertEqual(fields['publisher'], 'Korkein hallinto-oikeus / STT Info')
        self.assertIn('opiskelijan oleskelulupa', fields['text'])

    def test_two_rulings_with_the_same_title_are_two_stories(self):
        data = json.loads((FIXTURES / 'kho_same_title.json').read_text())
        old, new = data['published'], data['new']
        self.assertEqual(old['title'], new['title'])
        excluded = {'title:' + press_wire_title_key(old['title']),
                    'body:' + press_wire_body_key(old['text'])}
        self.assertIsNone(press_wire_duplicate(new['title'], NoLinks, excluded, new['text']))
        self.assertEqual(press_wire_duplicate(old['title'], NoLinks, excluded, old['text']),
                         'duplicate bulletin text')
        # A ruling with its own headline keeps the title check.
        own = 'KHO kumosi valtioneuvoston päätöksen ilmastosuunnitelmasta'
        self.assertEqual(press_wire_duplicate(own, NoLinks, {'title:' + press_wire_title_key(own)},
                                              'eri teksti'), 'duplicate title similarity')

    def test_label_does_not_relax_the_other_checks(self):
        with self.assertRaisesRegex(ValueError, 'Unverified STT Info public issuer'):
            source_fields(PAGE.replace(b'69820726', b'100'), 'sttinfo', URL, NOW)


if __name__ == '__main__':
    unittest.main()
