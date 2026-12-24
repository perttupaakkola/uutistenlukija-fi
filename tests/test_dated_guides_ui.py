"""Exercise native print disclosures, selection and screen restoration."""
from datetime import datetime
from pathlib import Path
import tempfile
import unittest
from ops import reader_check as reader
from ops.browser_check import browser, guard_requests
from news_mvp import site
from news_mvp.store import database
from guide_helpers import render_at


@unittest.skipUnless(Path(reader.CHROMIUM).is_file(), 'Configured Chromium is not installed')
class GuidePrinting(unittest.TestCase):
    def test_closed_tables_print_selected_town_and_restore_screen_state(self):
        root = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as temporary:
            folder = Path(temporary)
            (folder/'portal.js').write_bytes((root/'static/portal.js').read_bytes())
            (folder/'print.js').write_bytes((root/'static/guide-print.js').read_bytes())
            (folder/'guide.css').write_bytes((root/'static/guide-dates.css').read_bytes())
            (folder/'style.css').write_bytes((root/'static/style-readability.css').read_bytes())
            (folder/'index.html').write_text('''<!doctype html><meta charset="utf-8">
<link rel="stylesheet" href="/style.css"><link rel="stylesheet" href="/guide.css"><main><article class="guide-page single-article">
<div class="content"><section id="events"><details id="history"><summary>Aiemmat</summary>
<div class="guide-summary-table"><table><tr><th>Viikko</th><td>9</td></tr></table></div></details></section>
<section id="aukioloajat"><h2>Aukioloajat</h2><p id="common">Muut kaupungit ja yleiset tiedot</p>
<details class="guide-shop-hours"><summary>Kaikki kunnat</summary>
<section id="helsinki"><h3>Helsinki</h3><table><tr><td>9–13</td></tr></table></section>
<section id="oulu"><h3>Oulu</h3><table><tr><td>8–16</td></tr></table></section>
</details></section></div></article></main><script src="/portal.js" defer></script><script src="/print.js" defer></script>''')
            with reader.serve(folder) as base, reader.browser_slot(), browser() as cdp:
                guard_requests(cdp, base)
                reader.navigate(cdp, base+'/', 390, 'light')
                cdp.evaluate("document.querySelector('#history').open=false")
                cdp.call('Emulation.setEmulatedMedia', {'media':'print'})
                reader.wait(cdp, "document.querySelector('#history').open")
                self.assertEqual(cdp.evaluate("Array.from(document.querySelectorAll('table')).filter(t=>t.checkVisibility()).length"), 1)
                # No town chosen: the 200-page list stays out and the paper says how to get one town.
                self.assertTrue(cdp.evaluate("document.querySelector('.guide-print-note').checkVisibility()"))
                self.assertTrue(cdp.evaluate("document.querySelector('#common').checkVisibility()"))
                cdp.call('Emulation.setEmulatedMedia', {'media':'screen'})
                reader.wait(cdp, "!document.querySelector('#history').open")
                self.assertTrue(cdp.evaluate("document.querySelector('.guide-print-note')===null"))
                # Native fragment arrival opens the selected town. It also must
                # control printing without requiring the JS picker to exist.
                cdp.evaluate("location.hash='oulu'")
                reader.wait(cdp, "document.querySelector('.guide-shop-hours').open")
                cdp.call('Emulation.setEmulatedMedia', {'media':'print'})
                reader.wait(cdp, "document.querySelector('#helsinki').classList.contains('guide-print-omit')")
                self.assertFalse(cdp.evaluate("document.querySelector('#helsinki table').checkVisibility()"))
                self.assertTrue(cdp.evaluate("document.querySelector('#oulu table').checkVisibility()"))
                self.assertFalse(cdp.evaluate("document.querySelector('#history table').checkVisibility()"))
                self.assertFalse(cdp.evaluate("document.querySelector('#common').checkVisibility()"))
                self.assertEqual(cdp.evaluate("[...document.querySelectorAll('table')].filter(t=>t.checkVisibility()).length"), 1)
                cdp.call('Emulation.setEmulatedMedia', {'media':'screen'})
                reader.wait(cdp, "!document.querySelector('#helsinki').classList.contains('guide-print-omit')")
                self.assertFalse(cdp.evaluate("document.querySelector('#history').open"))
                self.assertTrue(cdp.evaluate("document.querySelector('.guide-shop-hours').open"))
                self.assertFalse(cdp.evaluate("document.querySelector('.guide-page').classList.contains('guide-print-selected')"))
                self.assertTrue(cdp.evaluate("document.querySelector('#common').checkVisibility()"))

    def test_real_printing_takes_one_town_not_every_town(self):
        # Emulated print media hid this: the browser's own print path printed 248 pages with a town chosen.
        import base64, re
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            with database(root/'state') as store:
                render_at(store, root/'site', datetime.fromisoformat('2026-12-23T14:30+00:00'),
                          state_dir=root/'state', public=True)
            with reader.serve(root/'site') as base, reader.browser_slot(), browser() as cdp:
                guard_requests(cdp, base)
                pages = {}
                for name, fragment in (('none', ''), ('town', '#vaasa')):
                    reader.navigate(cdp, base+'/oppaat/', 390, 'light')
                    reader.navigate(cdp, base+'/oppaat/joulu-2026/'+fragment, 390, 'light')
                    pdf = base64.b64decode(cdp.call('Page.printToPDF', {'paperWidth': 8.27, 'paperHeight': 11.69})['data'])
                    pages[name] = len(re.findall(rb'/Type\s*/Page\b', pdf))
                    self.assertEqual(cdp.evaluate("document.querySelectorAll('.guide-print-omit,.guide-print-note').length"), 0)
                self.assertLessEqual(pages['town'], 6, pages)
                self.assertLessEqual(pages['none'], 60, pages)
                self.assertGreater(pages['none'], pages['town'], pages)
                # The nightly check called this deliberate omission an unreadable page (24 Dec 2026).
                reader.navigate(cdp, base+'/oppaat/joulu-2026/', 1366, 'light', 'print')
                self.assertGreater(cdp.evaluate("document.querySelectorAll('.guide-print-omit').length"), 100)
                severe = lambda: {f['rule'] for f in cdp.evaluate(reader.RULES)['findings']} & {'unreadable-page', 'print-hidden-table'}
                self.assertEqual(severe(), set())
                cdp.evaluate("document.querySelector('.guide-print-note').remove()")
                self.assertEqual(severe(), {'unreadable-page', 'print-hidden-table'})

    def test_town_link_never_leaves_a_single_letter_at_320(self):
        # Use the real bundle, fonts, article link rules and complete event table.
        # A cell-only wrapping fix can still lose to the link's own cascade.
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            with database(root/'state') as store:
                render_at(store, root/'site', datetime.fromisoformat('2026-12-23T14:30+00:00'),
                          state_dir=root/'state', public=True)
            with reader.serve(root/'site') as base, reader.browser_slot(), browser() as cdp:
                guard_requests(cdp, base)
                for width in (320, 390):
                    reader.navigate(cdp, base+'/oppaat/uudenvuoden-ilotulitukset-2026/', width, 'light')
                    lines = cdp.evaluate("""(() => {
                      const link = [...document.querySelectorAll('th a')].find(e =>
                        e.textContent.replaceAll('\\u00ad','') === 'Maarianhamina');
                      const walker = document.createTreeWalker(link, NodeFilter.SHOW_TEXT);
                      const lines = new Map(); let node;
                      while (node = walker.nextNode()) for (let i=0;i<node.length;i++) {
                        if (!/[A-Za-zÅÄÖåäö]/.test(node.data[i])) continue;
                        const range = document.createRange(); range.setStart(node,i); range.setEnd(node,i+1);
                        const y = Math.round(range.getBoundingClientRect().top);
                        lines.set(y,(lines.get(y)||'')+node.data[i]);
                      }
                      return [...lines.values()];
                    })()""")
                    self.assertEqual(lines, ['Maarianhamina'], (width, lines))
