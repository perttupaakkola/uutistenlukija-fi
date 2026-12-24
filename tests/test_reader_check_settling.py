"""The reader check waits for pictures that scripts add after the page has loaded."""
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch
from ops import browser_check, reader_check as reader
from ops.browser_check import browser, guard_requests

ROOT = Path(__file__).resolve().parents[1]
PICTURE = (b'<svg xmlns="http://www.w3.org/2000/svg" width="160" height="107"><rect width="160" height="107"/></svg>')


class SlowSite(browser_check.QuietHandler):
    """A busy server: the story list and each picture take a while."""
    rows_delay = picture_delay = 0

    def do_GET(self):
        if self.path.endswith('/latest-stories.json'):
            time.sleep(self.rows_delay)
        if self.path.startswith('/mvp-assets/') and self.path.endswith('.jpg'):
            time.sleep(self.picture_delay)
            self.send_response(200)
            self.send_header('Content-Type', 'image/svg+xml')
            self.send_header('Content-Length', str(len(PICTURE)))
            self.end_headers()
            try:
                self.wfile.write(PICTURE)
            except OSError:
                pass  # The browser left the page.
            return
        super().do_GET()


@unittest.skipUnless(Path(reader.CHROMIUM).is_file(), 'Configured Chromium is not installed')
class ScriptedPictures(unittest.TestCase):
    def rules(self, rows, picture, seconds=None):
        with tempfile.TemporaryDirectory() as temporary:
            folder = Path(temporary)
            (folder/'mvp-assets').mkdir()
            # The real missing-page script with two rows captured from the live site on 24 Dec 2026.
            (folder/'search.js').write_bytes((ROOT/'static/search.js').read_bytes())
            (folder/'mvp-assets/latest-stories.json').write_bytes((ROOT/'tests/fixtures/missing_page_latest_stories.json').read_bytes())
            (folder/'index.html').write_text('<!doctype html><meta charset="utf-8"><main><h1>Sivua ei löytynyt</h1>'
                '<ol id="missing-latest"></ol></main><script src="/search.js" defer></script>')
            handler = type('Handler', (SlowSite,), {'rows_delay': rows, 'picture_delay': picture})
            with patch.object(browser_check, 'QuietHandler', handler), \
                    patch.object(reader, 'SETTLE_SECONDS', seconds or reader.SETTLE_SECONDS), \
                    browser_check.serve(folder) as base, reader.browser_slot(), browser() as cdp:
                guard_requests(cdp, base)
                reader.navigate(cdp, base+'/', 1366, 'light')
                self.assertEqual(cdp.evaluate("document.querySelectorAll('.missing-story-thumb').length"), 2)
                return {f['rule'] for f in cdp.evaluate(reader.RULES)['findings']}

    def test_late_rows_and_slow_pictures_are_waited_for(self):
        self.assertFalse(self.rules(.6, .6) & {'image-not-ready', 'broken-image'})

    def test_a_picture_that_does_not_arrive_is_still_reported(self):
        self.assertIn('image-not-ready', self.rules(0, 6, seconds=1))


if __name__ == '__main__':
    unittest.main()
