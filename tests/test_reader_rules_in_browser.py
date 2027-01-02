"""Run the reader check's rendered rule tests in every release.

They used to run only by hand, and one of them crashed unnoticed from 23 to 24 December 2026.
The hook tests that compare two sites need two servers, which the suite does not allow; run them with
`-m unittest ops.reader_browser_fixtures`."""
from contextlib import contextmanager
from pathlib import Path
import unittest
from unittest.mock import patch
from news_mvp import styles
from ops import reader_browser_fixtures as fixtures, reader_check as reader
from ops.browser_check import browser


@contextmanager
def suite_chromium(binary=None):
    """The suite's own bounded, offline browser."""
    with reader.browser_slot(), browser(binary) as cdp:
        # Every fixture rewrites the same address.
        cdp.call('Network.setCacheDisabled', {'cacheDisabled': True})
        yield cdp


_patch = patch.object(reader, 'chromium', suite_chromium)


def setUpModule():
    _patch.start()


def tearDownModule():
    _patch.stop()


# Subclasses, so that this module's setup applies to them.
class RenderedRules(fixtures.RenderedFixtures):
    pass


class RevisedRules(fixtures.RevisedRenderedRules):
    pass


class PrintedPage(unittest.TestCase):
    """The real stylesheet on paper (30.12.2026)."""
    setUpClass = classmethod(fixtures.RenderedFixtures.setUpClass.__func__)
    tearDownClass = classmethod(fixtures.RenderedFixtures.tearDownClass.__func__)
    SPLIT = """(()=>{const out=[];for(const a of document.querySelectorAll('a[href^="http"]')){const t=a.firstChild;
      for(const m of t.textContent.matchAll(/[A-Za-zÅÄÖåäö]{6,}/g)){const r=document.createRange();
        r.setStart(t,m.index);r.setEnd(t,m.index+m[0].length);
        if(new Set([...r.getClientRects()].filter(x=>x.width>0).map(x=>Math.round(x.top))).size>1)out.push(m[0])}}return out})()"""

    def page(self, main, width, media):
        css = styles.build(Path(__file__).resolve().parents[1]/'static')
        (self.root/'index.html').write_text('<!doctype html><html lang="fi" class="reader-page"><meta charset="utf-8"><style>'
            + (css if isinstance(css, str) else css.decode()) + '</style><body class="reader-page">' + main
            + '<dialog id="consent-dialog"><p>Autatko meitä?</p></dialog></body></html>')
        reader.navigate(self.cdp, self.base+'/', width, 'light', media)

    def test_a_printed_address_does_not_break_the_words_of_its_link(self):
        # Lohja's row in the school guide: "pe/nkk/arit" beside its long address.
        address = ('https://peda.net/lohja/lukiokoulutus/lohjan-lukio/toly/oppiaineet/sy/yll%C3%A4pito/pdf-t/pdf_mappi/'
                   'opiskelijoiden-kalenteri-2026-2027-taulukko1.pdf:file/download/9b3c3b396c71cd41c08d668ded52ec22a99c5d53/'
                   'Opiskelijoiden%20kalenteri%202026-2027%20-%20Taulukko1.pdf')
        link = lambda word, kind='': f'<a {kind}href="{address}" rel="noopener noreferrer">{word}</a>'
        guide = ('<main><article class="single-article guide-page"><div class="content"><details open class="guide-lookup"><summary>Kunnat</summary>'
                 f'<ul><li><strong>Lohja</strong>, {link("penkkarit")} to 11.2.</li></ul></details>'
                 f'<ul><li>{link("tutustumispäivä")} ke</li></ul><p>Lähde: {link("Opintopolun hakutulokset")}</p></div></article>'
                 # Any link laid out as a button, wherever it is used next.
                 f'<p>{link("palovaroittimista", "style=display:inline-flex;overflow-wrap:anywhere ")}</p></main>')
        for width in (390, 718, 1366):
            with self.subTest(width=width):
                self.page(guide, width, 'print')
                self.assertIn('peda.net', self.cdp.evaluate(
                    "getComputedStyle(document.querySelector('li a'),'::after').content"))
                self.assertEqual(self.cdp.evaluate(self.SPLIT), [])
        # The tap size on a phone stays.
        self.page(guide, 390, 'screen')
        self.assertTrue(self.cdp.evaluate("[...document.querySelectorAll('.guide-page a')].every(a=>a.getBoundingClientRect().height>=44)"))

    def test_an_unanswered_consent_question_is_not_printed_over_the_page(self):
        shown = "(()=>{const d=document.querySelector('#consent-dialog');if(!d.open)d.showModal();return getComputedStyle(d).display})()"
        self.page('<main><p>Uutinen</p></main>', 718, 'print')
        self.assertEqual(self.cdp.evaluate(shown), 'none')
        self.page('<main><p>Uutinen</p></main>', 718, 'screen')
        self.assertEqual(self.cdp.evaluate(shown), 'block')


class FrontPageDateLine(unittest.TestCase):
    """The real front page with every form of the date label (2.1.2027: the lead's deadline ran off the phone).

    The release check sees only the label that is live that day, and a deadline leads the page rarely."""
    setUpClass = classmethod(fixtures.RenderedFixtures.setUpClass.__func__)
    tearDownClass = classmethod(fixtures.RenderedFixtures.tearDownClass.__func__)
    LINE = """(()=>{const a=document.querySelector('.portal-lead__time'),b=a.getBoundingClientRect(),
      h=document.querySelector('#front-lead-title').getBoundingClientRect();
      const r=document.createRange();r.selectNodeContents(a);const text=[...r.getClientRects()].filter(x=>x.width>0);
      return {text:a.textContent,left:Math.min(...text.map(x=>x.left)),right:Math.max(...text.map(x=>x.right)),
        height:b.height,below:h.top-Math.max(...text.map(x=>x.bottom)),width:innerWidth}})()"""

    def test_a_date_label_of_any_length_stays_on_the_phone(self):
        import test_editions
        from news_mvp import site
        jobs = test_editions.articles()
        deadline = '<time datetime="2027-04-30">30.4.2027</time>'
        stamp = '<time datetime="2027-01-01T12:13:08Z">31.12. klo 14.13</time>'
        labels = {
            'plain': f'Pääuutinen · julkaistu {stamp}',
            'deadline': f'Pääuutinen · julkaistu {stamp} · Määräpäivä&nbsp;{deadline}',
            'corrected': f'Korjattu {stamp}',
            # A label nobody has written yet.
            'longer': f'Pääuutinen · julkaistu {stamp} · päivitetty {stamp} · Määräpäivä&nbsp;{deadline}',
        }
        for name, label in labels.items():
            with patch.object(site, 'edition_time_html', lambda job, edition, *, lead=False: label):
                test_editions.build(self.root, jobs, test_editions.MORNING, test_editions.MORNING.date())
            for width in (320, 351, 360, 390, 430, 718, 900):
                with self.subTest(label=name, width=width):
                    reader.navigate(self.cdp, self.base+'/', width, 'light')
                    line = self.cdp.evaluate(self.LINE)
                    self.assertGreaterEqual(line['left'], 0)
                    self.assertLessEqual(line['right'], line['width'])
                    self.assertGreaterEqual(line['height'], 44)
                    self.assertGreater(line['below'], 0)
                    faults = [f for f in self.cdp.evaluate(reader.RULES)['findings']
                              if f['rule'] in ('offscreen-text', 'sideways-overflow', 'clipped-text', 'overlapping-text')]
                    self.assertEqual([(f['rule'], f['component'], f['samples'][0].get('text')) for f in faults], [])
