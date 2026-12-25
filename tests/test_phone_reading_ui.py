"""Phone layout faults found on 25 Dec 2026, checked in the real browser with the built stylesheet."""
from pathlib import Path
import tempfile
import unittest
from ops import reader_check as reader
from ops.browser_check import browser, guard_requests
from news_mvp import styles

ROOT = Path(__file__).resolve().parents[1]
ROWS = ''.join(f'<tr><th scope="row"><a href="/x/">{name}</a></th><td>7–16</td><td>suljettu</td><td>{last}</td></tr>'
               for name, last in (('K-Citymarket Vaasa Kivihaka', '9–23'), ('K-Market Caloniuksenkatu', '10–21'),
                                  ('Kauppakeskus Ritaharju', '9–14, liikkeiden aukiolo vapaaehtoinen (esim. erikoisliikkeet)')))
PAGE = f'''<!doctype html><html lang="fi"><meta charset="utf-8"><link rel="stylesheet" href="/style.css"><main>
<article class="guide-page single-article"><div class="content"><details class="guide-shop-hours" open><summary>Kunnat</summary>
<section id="vaasa"><h3>Vaasa</h3><div class="guide-summary-table guide-lookup"><table><thead><tr><th>Myymälä</th><th>24.12.</th>
<th>25.12.</th><th>26.12.</th></tr></thead><tbody>{ROWS}</tbody></table></div></section></details></div></article>
<article class="single-article"><figure class="article-hero"><img src="/missing.jpg" srcset="/missing-640.jpg 640w" sizes="100vw" alt="Kuva" data-image-fallback="hero"></figure></article>
<div class="seuraa-page"><p class="seuraa-card__action"><a class="oma-kunta-btn oma-kunta-btn--primary" href="/x/">Tilaa</a></p></div>
</main><script src="/portal.js" defer></script></html>'''


@unittest.skipUnless(Path(reader.CHROMIUM).is_file(), 'Configured Chromium is not installed')
class PhoneReading(unittest.TestCase):
    def test_hours_fit_the_screen_and_controls_stay_readable(self):
        with tempfile.TemporaryDirectory() as temporary:
            folder = Path(temporary)
            (folder/'style.css').write_bytes(styles.build(ROOT/'static'))
            (folder/'portal.js').write_bytes((ROOT/'static/portal.js').read_bytes())
            (folder/'index.html').write_text(PAGE)
            with reader.serve(folder) as base, reader.browser_slot(), browser() as cdp:
                guard_requests(cdp, base)
                for width in (390, 360, 320):
                    with self.subTest(width=width):
                        reader.navigate(cdp, base+'/', width, 'light')
                        # The shop name used to take the whole screen; the hours were out of sight.
                        self.assertLessEqual(cdp.evaluate("(()=>{const w=document.querySelector('.guide-summary-table');return w.scrollWidth-w.clientWidth})()"), 1)
                        self.assertEqual(cdp.evaluate("[...document.querySelectorAll('th,td')].filter(c=>c.scrollWidth>c.clientWidth+1).map(c=>c.textContent).join('|')"), '')
                reader.wait(cdp, "!!document.querySelector('.image-unavailable__message')")
                self.assertFalse(cdp.evaluate("document.querySelector('.article-hero img').checkVisibility()"))
                cdp.call('DOM.enable'); cdp.call('CSS.enable')
                top = cdp.call('DOM.getDocument', {'depth': 0})['root']['nodeId']
                node = cdp.call('DOM.querySelector', {'nodeId': top, 'selector': '.oma-kunta-btn--primary'})['nodeId']
                cdp.call('CSS.forcePseudoState', {'nodeId': node, 'forcedPseudoClasses': ['hover']})
                cdp.evaluate("new Promise(r=>setTimeout(r,400))")
                self.assertEqual(cdp.evaluate("getComputedStyle(document.querySelector('.oma-kunta-btn--primary')).color"), 'rgb(255, 255, 255)')


if __name__ == '__main__':
    unittest.main()
