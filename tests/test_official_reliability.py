"""Offline regression tests for official-source reliability fixes."""
import io
import socket
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError, URLError

from news_mvp import official
from news_mvp.official_additional import press_wire_publisher_allowed, source_fields as additional_source_fields


FIXTURES = Path(__file__).parent / 'fixtures'
STAT_FIXTURE = FIXTURES / 'statfin_primary_data' / 'source.html'
EPRESSI_FIXTURE = FIXTURES / 'official_sources' / 'epressi_release.html'
BODY_TEXT = (
    'Tilastokeskuksen ennakkotietojen mukaan fossiilisten polttoaineiden ja turpeen '
    'kulutus väheni 10 prosenttia vuonna 2025. Energian kokonaiskulutus laski edelliseen '
    'vuoteen verrattuna, ja uusiutuvien energialähteiden osuus kasvoi selvästi.'
)


def http_error(url, code, reason='Error', headers=None):
    return HTTPError(url, code, reason, headers or {}, io.BytesIO(b''))


def stat_html(*, meta_date='16.12.2026', header_times=('2026-12-16T06:00:00.000Z',),
              cube_times=('2026-11-26T06:00:00.000Z',), include_cube_wrapper=True):
    meta = f'<meta name="tk.published" content="{meta_date}">' if meta_date is not None else ''
    header_tags = ''.join(f'<span><time dateTime="{t}">{t[:10]}</time></span>' for t in header_times)
    if include_cube_wrapper:
        cube_tags = ''.join(
            '<div class="CubeAttribute_cubeAttribute__Cty5s">'
            '<div id="publishDateTitle-12ab">Päivitetty:</div>'
            f'<div><time dateTime="{t}">{t[:10]}</time></div></div>'
            for t in cube_times
        )
    else:
        cube_tags = ''.join(f'<time dateTime="{t}">{t[:10]}</time>' for t in cube_times)
    return (
        f'<!DOCTYPE html><html lang="fi"><head>{meta}'
        '<meta property="og:title" content="Fossiilisten polttoaineiden ja turpeen kulutus väheni 10 % vuonna 2025 | Tilastokeskus">'
        '</head><body><main>'
        '<h1>Fossiilisten polttoaineiden ja turpeen kulutus väheni 10 % vuonna 2025</h1>'
        f'{header_tags}'
        f'<div class="julkaisu_ingressText__abc"><p>{BODY_TEXT}</p></div>'
        f'{cube_tags}'
        '</main></body></html>'
    ).encode('utf-8')


class StatFiTimestampTests(unittest.TestCase):
    def test_release_with_older_cube_update_timestamp_succeeds(self):
        raw = stat_html(
            meta_date='16.12.2026',
            header_times=('2026-12-16T06:00:00.000Z',),
            cube_times=('2026-12-16T06:00:00.000Z', '2026-11-26T06:00:00.000Z'),
        )
        fields = official.source_fields(raw, 'stat')
        self.assertEqual(fields['published_at'], '2026-12-16T06:00:00.000Z')
        self.assertEqual(fields['title'], 'Fossiilisten polttoaineiden ja turpeen kulutus väheni 10 % vuonna 2025')

    def test_historical_statfin_fixture_unchanged_and_handles_older_cube(self):
        raw = STAT_FIXTURE.read_bytes()
        self.assertEqual(official.source_fields(raw, 'stat')['published_at'], '2026-10-02T05:00:00+00:00')
        # Replace only the second occurrence (inside CubeAttribute) with an earlier update date.
        target = b'id="publishDateTitle-15b9">P\xc3\xa4ivitetty<!-- -->:</div><div><time dateTime="2026-10-02T05:00:00+00:00">'
        replacement = b'id="publishDateTitle-15b9">P\xc3\xa4ivitetty<!-- -->:</div><div><time dateTime="2026-09-15T05:00:00+00:00">'
        self.assertIn(target, raw)
        mutated = raw.replace(target, replacement, 1)
        self.assertEqual(official.source_fields(mutated, 'stat')['published_at'], '2026-10-02T05:00:00+00:00')

    def test_missing_or_ambiguous_header_timestamp_fails_closed(self):
        cases = (
            ('two header times before cube', stat_html(
                header_times=('2026-12-16T06:00:00.000Z', '2026-12-15T06:00:00.000Z'),
                cube_times=('2026-11-26T06:00:00.000Z',))),
            ('two times with no cube boundary', stat_html(
                header_times=('2026-12-16T06:00:00.000Z',),
                cube_times=('2026-11-26T06:00:00.000Z',),
                include_cube_wrapper=False)),
            ('zero header times with two cube times', stat_html(
                header_times=(),
                cube_times=('2026-12-16T06:00:00.000Z', '2026-11-26T06:00:00.000Z'))),
            ('no timestamps at all', stat_html(header_times=(), cube_times=())),
        )
        for label, raw in cases:
            with self.subTest(label=label):
                with self.assertRaisesRegex(ValueError, 'Missing or ambiguous publication timestamp'):
                    official.source_fields(raw, 'stat')

    def test_tk_published_missing_or_disagreement_fails_closed(self):
        for meta_date in (None, '', '15.12.2026', 'not-a-date'):
            with self.subTest(meta_date=meta_date):
                raw = stat_html(
                    meta_date=meta_date,
                    header_times=('2026-12-16T06:00:00.000Z',),
                    cube_times=('2026-11-26T06:00:00.000Z',),
                )
                with self.assertRaisesRegex(ValueError, 'Publication date disagreement'):
                    official.source_fields(raw, 'stat')


class TransientRetryTests(unittest.TestCase):
    STAT_URL = 'https://stat.fi/fi/julkaisu/cmg4x4resklnr07w06sesve3n'
    EC_URL = 'https://ec.europa.eu/commission/presscorner/api/rss?language=fi&pagesize=100'
    HEL_URL = 'https://www.hel.fi/fi/uutiset/rss'

    def setUp(self):
        official._last_host_fetch.clear()

    def test_stat_fi_retries_502_503_504_and_recovers(self):
        for code in (502, 503, 504):
            calls = []

            def fake_fetch(url, hosts, status=code):
                calls.append(url)
                if len(calls) < 3:
                    raise http_error(url, status, 'Bad Gateway')
                return b'<html>ok</html>', 'text/html', url

            with self.subTest(code=code), \
                    patch.object(official, 'fetch', side_effect=fake_fetch), \
                    patch('time.sleep') as sleep:
                self.assertEqual(official.response(self.STAT_URL, ['stat.fi']), b'<html>ok</html>')
            self.assertEqual(len(calls), 3)
            self.assertEqual([c.args[0] for c in sleep.call_args_list], list(official.TRANSIENT_RETRY_PAUSES))

    def test_stat_fi_502_is_bounded_and_propagates(self):
        calls = []

        def fake_fetch(url, hosts):
            calls.append(url)
            raise http_error(url, 502, 'Bad Gateway')

        with patch.object(official, 'fetch', side_effect=fake_fetch), patch('time.sleep') as sleep:
            with self.assertRaises(HTTPError) as ctx:
                official.response(self.STAT_URL, ['stat.fi'])
        self.assertEqual(ctx.exception.code, 502)
        self.assertEqual(len(calls), len(official.TRANSIENT_RETRY_PAUSES) + 1)
        self.assertEqual([c.args[0] for c in sleep.call_args_list], list(official.TRANSIENT_RETRY_PAUSES))

    def test_stat_fi_retries_timeout_and_urlerror_timeout_bounded(self):
        for exc_factory in (
            lambda: TimeoutError('timed out'),
            lambda: socket.timeout('read timed out'),
            lambda: URLError(TimeoutError('connect timed out')),
        ):
            calls = []

            def recover(url, hosts, make_exc=exc_factory):
                calls.append(url)
                if len(calls) == 1:
                    raise make_exc()
                return b'<html>ok</html>', 'text/html', url

            with self.subTest(kind=type(exc_factory()).__name__, mode='recover'), \
                    patch.object(official, 'fetch', side_effect=recover), \
                    patch('time.sleep') as sleep:
                self.assertEqual(official.response(self.STAT_URL, ['stat.fi']), b'<html>ok</html>')
            self.assertEqual(len(calls), 2)
            self.assertEqual([c.args[0] for c in sleep.call_args_list], [official.TRANSIENT_RETRY_PAUSES[0]])

            calls.clear()

            def always_fail(url, hosts, make_exc=exc_factory):
                calls.append(url)
                raise make_exc()

            with self.subTest(kind=type(exc_factory()).__name__, mode='exhaust'), \
                    patch.object(official, 'fetch', side_effect=always_fail), \
                    patch('time.sleep'):
                with self.assertRaises((TimeoutError, URLError)):
                    official.response(self.STAT_URL, ['stat.fi'])
            self.assertEqual(len(calls), len(official.TRANSIENT_RETRY_PAUSES) + 1)

    def test_stat_fi_does_not_retry_non_transient_errors(self):
        for err in (
            http_error(self.STAT_URL, 404, 'Not Found'),
            http_error(self.STAT_URL, 500, 'Internal Server Error'),
            http_error(self.STAT_URL, 429, 'Too Many Requests'),
            URLError(OSError('connection refused')),
        ):
            calls = []

            def fail_once(url, hosts, error=err):
                calls.append(url)
                raise error

            with self.subTest(err=repr(err)), \
                    patch.object(official, 'fetch', side_effect=fail_once), \
                    patch('time.sleep') as sleep:
                with self.assertRaises(OSError):
                    official.response(self.STAT_URL, ['stat.fi'])
            self.assertEqual(len(calls), 1)
            sleep.assert_not_called()

    def test_other_host_502_and_timeout_not_retried(self):
        for err in (http_error(self.HEL_URL, 502, 'Bad Gateway'), TimeoutError('timed out')):
            calls = []

            def fail_once(url, hosts, error=err):
                calls.append(url)
                raise error

            with self.subTest(err=repr(err)), \
                    patch.object(official, 'fetch', side_effect=fail_once), \
                    patch('time.sleep') as sleep:
                with self.assertRaises(OSError):
                    official.response(self.HEL_URL, ['www.hel.fi'])
            self.assertEqual(len(calls), 1)
            sleep.assert_not_called()

    def test_ec_europa_eu_is_spaced_and_retries_429_bounded(self):
        now = [2000.0]
        slept = []

        def fake_sleep(seconds):
            slept.append(seconds)
            now[0] += seconds

        with patch.object(official, 'fetch', side_effect=lambda u, h: (b'<rss/>', 'application/rss+xml', u)), \
                patch('time.monotonic', side_effect=lambda: now[0]), \
                patch('time.sleep', side_effect=fake_sleep):
            official.response(self.EC_URL, ['ec.europa.eu'])
            official.response(self.EC_URL, ['ec.europa.eu'])
        self.assertEqual(len(slept), 1)
        self.assertAlmostEqual(slept[0], official.HOST_SPACING_SECONDS['ec.europa.eu'], places=2)

        official._last_host_fetch.clear()
        calls = []

        def flaky_ec(url, hosts):
            calls.append(url)
            if len(calls) == 1:
                raise http_error(url, 429, 'Too Many Requests', {'Retry-After': '7'})
            return b'<rss/>', 'application/rss+xml', url

        with patch.object(official, 'fetch', side_effect=flaky_ec), patch('time.sleep') as sleep:
            self.assertEqual(official.response(self.EC_URL, ['ec.europa.eu']), b'<rss/>')
        self.assertEqual(len(calls), 2)
        self.assertIn(7, [c.args[0] for c in sleep.call_args_list])

        official._last_host_fetch.clear()
        calls.clear()

        def always_429(url, hosts):
            calls.append(url)
            raise http_error(url, 429, 'Too Many Requests')

        with patch.object(official, 'fetch', side_effect=always_429), patch('time.sleep'):
            with self.assertRaises(HTTPError) as ctx:
                official.response(self.EC_URL, ['ec.europa.eu'])
        self.assertEqual(ctx.exception.code, 429)
        self.assertEqual(len(calls), len(official.RATE_LIMIT_PAUSES) + 1)


class BilingualRegionalCouncilTests(unittest.TestCase):
    URL = ('https://www.epressi.com/tiedotteet/kaupungit-ja-kunnat/'
           'kaupunki-uudistaa-koulukuljetusten-aikatauluja.html')
    NOW = datetime(2026, 10, 10, 20, 0, tzinfo=timezone.utc)

    def test_accepts_bilingual_regional_councils_including_epressi_extraction(self):
        spec = official.policy()['providers']['epressi']
        valid = (
            'Uudenmaan liitto – Nylands förbund',
            'Uudenmaan liitto - Nylands förbund',
            'Uudenmaan liitto / Nylands förbund',
            'Nylands förbund – Uudenmaan liitto',
            'Varsinais-Suomen liitto – Egentliga Finlands förbund',
            'Pohjanmaan liitto – Österbottens förbund',
            'Keski-Pohjanmaan liitto – Mellersta Österbottens förbund',
            'Kymenlaakson liitto – Kymmenedalens förbund',
        )
        for publisher in valid:
            with self.subTest(publisher=publisher):
                allowed, reason = press_wire_publisher_allowed(publisher, spec)
                self.assertTrue(allowed)
                self.assertEqual(reason, 'regional council')

        page = EPRESSI_FIXTURE.read_bytes().replace(
            b'Tampereen kaupunki',
            'Uudenmaan liitto – Nylands förbund'.encode('utf-8'),
        )
        fields = additional_source_fields(page, 'epressi', self.URL, self.NOW)
        self.assertEqual(fields['publisher'], 'Uudenmaan liitto – Nylands förbund / ePressi')

    def test_rejects_spoofed_associations_mismatched_pairs_companies_and_parties(self):
        spec = official.policy()['providers']['epressi']
        invalid = (
            ('Jokin liitto – Nylands förening', 'association or foundation'),
            ('Jokin liitto – Nylands förbund', 'association or foundation'),
            ('Uudenmaan liitto – Nylands förening', 'association or foundation'),
            ('Uudenmaan liitto – Österbottens förbund', 'association or foundation'),
            ('Uudenmaan liitto – Nylands förbund rf', 'association or foundation'),
            ('Uudenmaan liitto – Nylands förbund – Esimerkki', 'association or foundation'),
            ('Uudenmaan liitto – Nylands förbund Oy', 'company'),
            ('Uudenmaan liitto – Nylands förbund Ab', 'company'),
            ('Uudenmaan liitto – SDP', 'political party or politician feed'),
            ('Uudenmaan liitto – Kokoomus', 'political party or politician feed'),
        )
        for publisher, expected_reason in invalid:
            with self.subTest(publisher=publisher):
                allowed, reason = press_wire_publisher_allowed(publisher, spec)
                self.assertFalse(allowed)
                self.assertEqual(reason, expected_reason)


if __name__ == '__main__':
    unittest.main()
