"""8 Dec 2026: upload.wikimedia.org answered HTTP 429 three times in a row while the picture
finder downloaded full-size Commons originals (6000 px, multi-MB) for each candidate.
Fixture: a real Commons imageinfo answer (File:Tampere 2017 9.jpg, 6000x3375, 3.5 MB)."""
import io
import json
import pathlib
import unittest
import urllib.error
from unittest import mock

from news_mvp import imagery

FIXTURE = pathlib.Path(__file__).parent / 'fixtures' / 'wikimedia_commons_page_tampere.json'


class _Response(io.BytesIO):
    status = 200

    def __init__(self, url, raw):
        super().__init__(raw)
        self._url = url

    def geturl(self):
        return self._url

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class WikimediaThumbnailAndBackoff(unittest.TestCase):
    def setUp(self):
        imagery._WIKIMEDIA_BACKOFF['until'] = 0.0
        self.page = json.loads(FIXTURE.read_text())

    tearDown = setUp

    def test_real_commons_page_downloads_thumbnail_not_6000px_original(self):
        candidate = imagery._commons_candidate(self.page)
        self.assertIsNotNone(candidate)
        self.assertTrue(candidate['image_url'].startswith('https://upload.wikimedia.org/'))
        self.assertTrue(candidate['download_url'].startswith(
            'https://thumb.wikimedia.org/wikipedia/commons/thumb/'))
        opened = []

        def fake_open(request, host, timeout=None, credentialed=True):
            opened.append((request.full_url, host))
            return _Response(request.full_url, b'jpegbytes')

        with mock.patch.object(imagery, '_open', side_effect=fake_open):
            self.assertEqual(imagery._get_wikimedia_bytes(candidate), b'jpegbytes')
        self.assertEqual(opened, [(candidate['download_url'], 'thumb.wikimedia.org')])

    def test_429_pauses_wikimedia_instead_of_asking_again_per_candidate(self):
        candidate = imagery._commons_candidate(self.page)
        calls = []

        def refuse(request, host, timeout=None, credentialed=True):
            calls.append(host)
            raise urllib.error.HTTPError(request.full_url, 429, 'Too Many Requests', {}, None)

        with mock.patch.object(imagery, '_open', side_effect=refuse):
            self.assertIsNone(imagery._get_wikimedia_bytes(candidate))
            self.assertIsNone(imagery._get_wikimedia_bytes(candidate))
        self.assertEqual(len(calls), 1)
        self.assertTrue(imagery._wikimedia_backing_off())

        page2 = json.loads(FIXTURE.read_text())
        page2['pageid'] = 153651864
        searches = []
        with mock.patch.object(imagery, '_wikimedia_search',
                               side_effect=lambda q: searches.append(q) or
                               {'query': {'pages': [self.page, page2]}}):
            result = imagery.fetch_wikimedia({'title': 'Tampere'}, '/nonexistent',
                                             subject='Tampere', decision={'concepts': []})
        self.assertIsNone(result)
        self.assertEqual(searches, [])

    def test_mid_search_429_stops_remaining_candidates(self):
        page2 = json.loads(FIXTURE.read_text())
        page2['pageid'] = 153651864
        calls = []

        def refuse(request, host, timeout=None, credentialed=True):
            calls.append(host)
            raise urllib.error.HTTPError(request.full_url, 429, 'Too Many Requests', {}, None)

        with mock.patch.object(imagery, '_wikimedia_search',
                               return_value={'query': {'pages': [self.page, page2]}}), \
                mock.patch.object(imagery, '_relevance', return_value=5), \
                mock.patch.object(imagery, '_open', side_effect=refuse):
            result = imagery.fetch_wikimedia({'title': 'Tampere'}, '/nonexistent',
                                             subject='Tampere', decision={'concepts': []})
        self.assertIsNone(result)
        self.assertEqual(calls, ['thumb.wikimedia.org'])


if __name__ == '__main__':
    unittest.main()
