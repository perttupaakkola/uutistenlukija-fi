from style_support import css as stylesheet_css
"""Plain article/archive defects identified in the December stories audit."""
import copy
import html
import shutil
import subprocess
import unittest

from news_mvp import continuations, site


class ArticleUIRepairs(unittest.TestCase):
    def test_long_headline_is_served_whole_and_hyphenated_by_the_browser(self):
        # 1 Jan 2027: ChatGPT's find tool had no match for "risteilyohjuksesta" in our story with that headline.
        title = 'Presidentti: Venäjä myönsi vastuunsa risteilyohjuksesta'
        self.assertEqual(site.headline_html(title), title)
        script = 'data-reader-module="guide-hyphens"'
        self.assertIn(script, site.page('T', f'<h1>{title}</h1>', '/uutiset/x/'))
        self.assertNotIn(script, site.page('T', '<h1>Lyhyt otsikko</h1><p>risteilyohjuksesta</p>', '/uutiset/x/'))

    def test_long_headline_uses_syllable_hyphens_without_changing_words(self):
        title = 'Espooseen kuukausipysäköinti 20 alueelle & <muualle>'
        rendered = site.hyphenated_html(title)
        self.assertIn('kuu&shy;kau', rendered)
        self.assertEqual(html.unescape(rendered).replace('\u00ad', ''), title)

    def test_loan_words_inside_compounds_break_before_their_opening_consonants(self):
        for word, expected in (
                ('tuloveroprosentit', 'tu|lo|ve|ro|pro|sen|tit'),
                ('tasavallanpresidentti', 'ta|sa|val|lan|pre|si|dent|ti'),
                ('kaupunkistrategiasta', 'kau|pun|ki|stra|te|gi|as|ta')):
            self.assertEqual(html.unescape(site.hyphenated_html(word)).replace('\u00ad', '|'), expected)

    def test_chart_lead_date_label_has_no_dark_box(self):
        from pathlib import Path
        css = stylesheet_css()
        rule = '.portal-lead.portal-lead--data-chart .portal-lead__time{background:none;padding-inline:0}'
        self.assertGreater(css.index(rule), css.index('.portal-lead__time{display:inline-block'))

    def test_only_cited_sources_are_listed_without_renumbering_citations(self):
        sources = [{"id": key, "publisher": "Lähde", "title": key,
                    "url": "https://example.invalid/" + key,
                    "published_at": "2026-12-21T12:00:00+02:00"} for key in "ABC"]
        draft = {"paragraphs": [{"text": "Teksti", "source_ids": ["A", "C"]}]}
        before = copy.deepcopy(sources)
        html = site.source_list_html(sources, draft)
        self.assertIn('id="lahde-1"', html)
        self.assertNotIn('id="lahde-2"', html)
        self.assertIn('id="lahde-3" value="3"', html)
        self.assertEqual(site.cited_source_ids(draft), {"A", "C"})
        self.assertEqual(sources, before)

    def test_source_midnight_is_date_only_and_real_clock_is_preserved(self):
        self.assertEqual(site.source_time_html("2026-12-21T00:00:00+02:00"),
                         '<time datetime="2026-12-21">21.12.2026</time>')
        self.assertIn('klo 12.30', site.source_time_html("2026-12-21T10:30:00Z"))

    def test_liedon_matches_the_existing_lieto_municipality(self):
        subject = continuations.subject({}, {"title": "Liedon riippusilta romahti osittain"})
        self.assertIn("Lieto", subject.places)
        self.assertIn(("Lieto", "lieto"), site.oma_kunta.match_municipalities(subject.places))

    def test_native_share_failure_copies_but_cancellation_stays_silent(self):
        code = r'''
const vm = require('vm'), fs = require('fs'), assert = require('assert');
async function run(kind) {
 let callback, copies=0;
 const feedback = {textContent:''};
 const button={getAttribute:n=>n==='data-share-url'?'https://uutistenlukija.fi/uutiset/test/':'feedback',addEventListener:(type,fn)=>{callback=fn;}};
 const document={title:'Testi',documentElement:{style:{},setAttribute(){}},addEventListener(){},
   getElementById:id=>id==='feedback'?feedback:null,
   querySelectorAll:selector=>selector==='[data-share-url]'?[button]:[]};
 const window={navigator:{share:async()=>{if(kind!=='success')throw {name:kind};},clipboard:{writeText:async()=>{copies++;}}},isSecureContext:true};
 vm.runInNewContext(fs.readFileSync('static/portal.js','utf8'),{document,window});
 await callback();return {copies,text:feedback.textContent};
}
(async()=>{
 assert.deepStrictEqual(await run('NotAllowedError'),{copies:1,text:'Linkki kopioitu.'});
 assert.deepStrictEqual(await run('AbortError'),{copies:0,text:''});
 assert.deepStrictEqual(await run('success'),{copies:0,text:'Jakaminen avattiin.'});
})().catch(error=>{console.error(error);process.exitCode=1;});
'''
        result = subprocess.run(["node", "-e", code], cwd=site.ROOT,
                                text=True, capture_output=True, timeout=15)
        self.assertEqual(result.returncode, 0, result.stderr)
