"""Phone layout faults found on 25 Dec 2026, checked in the real browser with the built stylesheet."""
from pathlib import Path
import tempfile
import unittest
from ops import reader_check as reader
from ops.browser_check import browser, guard_requests
from news_mvp import styles, utility_guides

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


    def test_programme_shows_time_and_place_without_scrolling(self):
        # 25 Dec: the New Year list, our most-read page, showed when but not where on a phone.
        rows = [utility_guides._event_row({'town': town}, when, place) for town, when, place in (
            ('Alavieska', '1.1. klo 00.00 ilotulitus', 'Anttilanranta'),
            ('Lappeenranta', 'Klo 17 lastenohjelmaa, 18–22 valot. Ilotulitusta ei ole ilmoitettu.', 'liikekeskuksen piha'))]
        table = utility_guides._lookup_table('Ohjelma', ('Kunta', 'Aika ja ohjelma', 'Paikka'), rows, ' programme-table')
        self.assertEqual((table.count('role="row"'), table.count('role="cell"'), table.count('role="rowheader"')), (3, 4, 2))
        with tempfile.TemporaryDirectory() as temporary:
            folder = Path(temporary)
            (folder/'style.css').write_bytes(styles.build(ROOT/'static'))
            (folder/'index.html').write_text('<!doctype html><html lang="fi"><meta charset="utf-8"><link rel="stylesheet" href="/style.css">'
                                             '<main><article class="guide-page single-article"><div class="content">' + table + '</div></article></main></html>')
            with reader.serve(folder) as base, reader.browser_slot(), browser() as cdp:
                guard_requests(cdp, base)
                for width in (390, 360, 320):
                    with self.subTest(width=width):
                        reader.navigate(cdp, base+'/', width, 'light')
                        self.assertTrue(cdp.evaluate("[...document.querySelectorAll('td:last-child')].every(c=>{const r=document.createRange();r.selectNodeContents(c);"
                                                     "const b=r.getBoundingClientRect();return b.width>0&&b.left>=0&&b.right<=innerWidth})"))
                        # A place name of 13 letters stays on one line.
                        self.assertLess(cdp.evaluate("(()=>{const r=document.createRange();r.selectNodeContents(document.querySelector('td:last-child'));return r.getBoundingClientRect().height})()"), 32)
                reader.navigate(cdp, base+'/', 1280, 'light')
                self.assertEqual(cdp.evaluate("getComputedStyle(document.querySelector('tbody tr')).display"), 'table-row')

    def test_guide_tables_of_dates_and_figures_fit_a_phone(self):
        # 25 Dec: the winter holiday dates of every town stood off the right edge of the screen.
        import datetime
        import re
        from news_mvp import site
        names = ('joulu-2026', 'koulujen-loma-ajat-2026-2027', 'elakkeet-2027', 'valityspalkkiot-2026', 'kunnallisvero-2027')
        now = datetime.datetime(2026, 12, 27, 9, tzinfo=datetime.timezone.utc)
        found = {guide['path'].strip('/').split('/')[-1]: guide for guide in utility_guides.guides(now)}
        with tempfile.TemporaryDirectory() as temporary:
            folder = Path(temporary)
            (folder/'style.css').write_bytes(styles.build(ROOT/'static'))
            for name in names:
                body = re.search('<main.*</main>', utility_guides.render_guide(found[name], site.page, True), re.S)[0]
                (folder/name).mkdir()
                (folder/name/'index.html').write_text('<!doctype html><html lang="fi"><meta charset="utf-8">'
                                                      '<link rel="stylesheet" href="/style.css">' + body + '</html>')
            with reader.serve(folder) as base, reader.browser_slot(), browser() as cdp:
                guard_requests(cdp, base)
                for name in names:
                    for width in (390, 360):
                        with self.subTest(name=name, width=width):
                            reader.navigate(cdp, f'{base}/{name}/', width, 'light')
                            wide = cdp.evaluate("[...document.querySelectorAll('main table')].map(t=>t.closest('.guide-summary-table'))"
                                                ".filter(w=>w.scrollWidth-w.clientWidth>1&&!(innerWidth<390&&w.querySelector('td:nth-child(5)')))"
                                                ".map(w=>w.innerText.slice(0,60)).join('|')")
                            self.assertEqual(wide, '')
                            # 26 Dec: hiding a heading row and repeating it as ::before text is refused by the release's reader check.
                            hidden = cdp.evaluate("[...document.querySelectorAll('main table tr, main table th, main table td')]"
                                                  ".filter(e=>e.textContent.trim()&&!e.closest('details:not([open])')&&!e.checkVisibility())"
                                                  ".map(e=>e.textContent.trim().slice(0,60)).join('|')")
                            self.assertEqual(hidden, '')
                            self.assertGreater(cdp.evaluate("document.querySelectorAll('main table').length"), 0)


if __name__ == '__main__':
    unittest.main()
