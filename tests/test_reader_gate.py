"""Tiny rendered fixtures for the reader gate (one Chromium, one tab, serial)."""
from datetime import datetime, timezone
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import urllib.error

from ops import reader_check as reader


class RuleFunctions(unittest.TestCase):
    def test_browser_budget_is_exclusive_and_released(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=str(Path(tmp)/'browser.lock')
            with reader.browser_slot(path):
                with self.assertRaises(reader.BrowserFailure):
                    with reader.browser_slot(path,seconds=0):
                        self.fail('Concurrent browser slot was admitted')
            with reader.browser_slot(path,seconds=0):
                pass

    def test_explicit_dates_and_semantic_promises(self):
        now = datetime(2026, 12, 23, 12, tzinfo=timezone.utc)
        def row(text, **kw):
            return dict(text=text, selector='p', box={}, **kw)
        old = '26. lokakuuta 2026'
        self.assertEqual(len(reader.date_findings([row('Seuraava täysikuu on '+old)], now)), 1)
        self.assertEqual(reader.date_findings([row('Julkaistu '+old)], now), [])
        self.assertEqual(reader.date_findings([row('Seuraava täysikuu on 24.12.2026')], now), [])
        self.assertEqual(len(reader.date_findings([row('Suljettu 22.12.2026 asti')], now)), 1)
        self.assertEqual(reader.date_findings([row('Tilanne ohi, oli voimassa 22.12.2026 asti')], now), [])
        self.assertEqual(len(reader.date_findings([row('Ajankohtainen opas', end='2026-12-22')], now)), 1)
        self.assertEqual(len(reader.date_findings([row('Varoitus',end='2026-12-23T11:00:00Z')],now)),1)
        self.assertEqual(reader.date_findings([row('Varoitus',end='2026-12-23T13:00:00Z')],now),[])
        self.assertEqual(reader.dates_in('31.2.2026'), [])
        self.assertEqual(reader.date_findings([row('Julkaistu 3.12.2026. Kausi päättyy 10.12.')],now), [])
        self.assertEqual(reader.date_findings([row('Alepa Westend – uudenvuodenpäivänä 9–22 (S-kaupat 17.12.2026)')],now), [])
        self.assertEqual(len(reader.date_findings([row('Warning ends 22.12.2026')],now)),1)
        self.assertEqual(reader.date_findings([row('Voimassa 31.12.2026 saakka (tarkistettu 17.12.2026)')],now),[])
        self.assertEqual(len(reader.date_findings([row('Seuraava täysikuu on 23.12.2026 klo 03.28 Suomen aikaa.')],now)),1)
        self.assertEqual(reader.date_findings([row('Seuraava täysikuu on 23.12.2026 klo 23.28 Suomen aikaa.')],now),[])
        self.assertEqual(len(reader.date_findings([row('Voimassa 23.12.2026 klo 03.28 saakka')],now)),1)
        self.assertEqual(reader.date_findings([row('Iitti: to 31.12.2026. Tilaisuus päättyy ilotulitukseen, jonka aikaa ei ole ilmoitettu. (Iitin kunta 16.12.2026)')],now),[])
        self.assertEqual(len(reader.date_findings([row('Tilaisuus päättyy 22.12.2026. (Kunta 16.12.2026)')],now)),1)

    def test_pixel_comparison_requires_declared_types_and_design_screenshots(self):
        from PIL import Image
        with tempfile.TemporaryDirectory() as tmp:
            a, b = Path(tmp)/'old.png', Path(tmp)/'new.png'
            Image.new('RGB', (12,12), 'white').save(a)
            Image.new('RGB', (12,12), 'black').save(b)
            def case(path):
                return [{'id': 'guide/a/390/light', 'type': 'guide', 'page': '/oppaat/a/',
                         'screenshots': [{'id': 'guide/a/390/light/main-0', 'region': 'main', 'path': str(path)}]}]
            self.assertEqual(reader.pixel_difference(a,b)['fraction'], 1)
            changes, failures = reader.compare_cases(case(a),case(b),{'page_types': []})
            self.assertEqual(failures[0]['rule'], 'undeclared-change')
            self.assertEqual(reader.compare_cases(case(a),case(b),{'page_types': ['guide']})[1], [])
            self.assertEqual(reader.compare_cases(case(a),case(b),{'page_types': ['all']})[1][0]['rule'], 'unlisted-design-screenshot')
            self.assertEqual(reader.compare_cases(case(a),case(b),{'page_types': ['all'], 'screenshots': [changes[0]['id']]})[1], [])
            self.assertEqual(reader.compare_cases(case(a),case(a),{'page_types': []})[0], [])
            with self.assertRaises(ValueError):
                reader.compare_cases(case(a),case(b),{'page_types':'guide-extra'})

    def test_production_output_is_refused_before_any_write(self):
        with self.assertRaises(ValueError):
            reader.check_site('/missing', '/home/pertt/.local/share/uutistenlukija/reader-check')

    def test_source_sample_follows_redirect_to_failure_and_bounds_hosts(self):
        class RedirectToMissing:
            def __init__(self, handler):
                self.handler=handler()
            def open(self, request, timeout):
                self.handler.redirect_request(request,None,302,'Found',{},'https://final.example/missing')
                raise urllib.error.HTTPError('https://final.example/missing',404,'Missing',{},None)
        with patch('socket.getaddrinfo',return_value=[(2,1,6,'',('93.184.216.34',443))]), \
             patch('urllib.request.build_opener',side_effect=RedirectToMissing):
            rows=reader.source_sample(['https://source.example/link'],3)
        self.assertEqual(len(rows),1)
        self.assertFalse(rows[0]['ok'])
        self.assertEqual(rows[0]['status'],404)
        with patch('socket.getaddrinfo',return_value=[(2,1,6,'',('127.0.0.1',443))]), \
             patch('urllib.request.build_opener') as opener:
            self.assertEqual(reader.source_sample(['http://private.example/'],3),[])
            opener.assert_not_called()
        with patch('socket.getaddrinfo',side_effect=OSError('no DNS answer')):
            rows=reader.source_sample(['https://a.example/','https://b.example/','https://c.example/'],2)
        self.assertEqual(len(rows),2)
        self.assertTrue(all(not row['ok'] and 'DNS lookup failed' in row['reason'] for row in rows))


if __name__ == '__main__':
    unittest.main()
