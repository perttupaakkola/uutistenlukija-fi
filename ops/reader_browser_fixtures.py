"""CLI-hook integration on tiny offline sites; one browser at a time."""
from datetime import datetime, timezone
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from ops import reader_check as reader


@unittest.skipUnless(Path(reader.CHROMIUM).is_file(), 'Configured Chromium is not installed')
class ReaderHookIntegration(unittest.TestCase):
    def test_missing_expected_route_refuses_with_http_context(self):
        with tempfile.TemporaryDirectory(prefix='reader-route-') as tmp:
            root=Path(tmp);site=root/'site';site.mkdir();(site/'index.html').write_text('<main>Etusivu</main>')
            report=reader.check_site(site,root/'evidence',pages=[{'type':'info','path':'/missing/'}],
                widths=(390,),themes=('light',),interactions=False)
            failure=next(f for f in report['findings'] if f['rule']=='route-unavailable')
            self.assertFalse(report['ok'])
            self.assertEqual(failure['status_code'],404)
            self.assertEqual(failure['page'],'/missing/')
            self.assertTrue(Path(failure['screenshot']).is_file())

    def test_release_http_cache_cannot_hide_a_changed_asset_on_candidate_origin(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);before=root/'before';after=root/'after'
            before.mkdir();after.mkdir()
            html='<link rel="stylesheet" href="/style.css"><main><h1>Uutinen</h1><p>Luettava teksti.</p></main>'
            for site in (before,after):(site/'index.html').write_text(html)
            (before/'style.css').write_text('body{background:white;color:#111}')
            (after/'style.css').write_text('body{background:white;color:#bbb}')
            report=reader.check_site(after,root/'evidence',mode='release',old=before,
                pages=[{'type':'info','path':'/'}],widths=(390,),themes=('light',),interactions=False)
            self.assertFalse(report['ok'])
            self.assertEqual(report['browser_http_cache'],'immutable-release-bundles')
            self.assertIn('contrast',{f['rule'] for f in report['findings']})

    def test_compare_refuses_undeclared_rendered_change(self):
        with tempfile.TemporaryDirectory(prefix='reader-compare-') as tmp:
            root=Path(tmp)
            before, after = root/'before', root/'after'
            before.mkdir(); after.mkdir()
            html='<!doctype html><meta charset="utf-8"><style>body{background:white;color:#111}</style><main><h1>Uutinen</h1><p>Alkuperäinen teksti.</p><a href="/">Etusivulle</a></main>'
            (before/'index.html').write_text(html)
            (after/'index.html').write_text(html)
            declaration=root/'changes.json'
            declaration.write_text(json.dumps({'page_types':[]}))
            options=dict(mode='compare',old=before,declaration=declaration,
                pages=[{'type':'front','path':'/'}],widths=(390,),themes=('light',),interactions=False,
                now=datetime(2026,12,23,14,30,tzinfo=timezone.utc))
            identical=reader.check_site(after,root/'identical',**options)
            self.assertTrue(identical['ok'], identical['findings'])
            self.assertEqual(identical['changes'],[])
            self.assertTrue(any(f['rule']=='small-target' for f in identical['remaining_findings']))
            (after/'index.html').write_text(html.replace('Alkuperäinen teksti.','Muuttunut teksti.'))
            changed=reader.check_site(after,root/'changed',**options)
            self.assertFalse(changed['ok'])
            self.assertIn('undeclared-change',{f['rule'] for f in changed['findings']})
            self.assertTrue(all(Path(c['after']).is_file() for c in changed['changes']))

    def test_nightly_uses_tomorrow_in_browser_and_report(self):
        with tempfile.TemporaryDirectory(prefix='reader-nightly-') as tmp:
            root=Path(tmp);site=root/'site';site.mkdir()
            (site/'index.html').write_text('<!doctype html><style>body{background:white;color:#111}</style><main><h1>Tänään</h1><p>Luettava sivu.</p></main><script>document.title=new Date().toISOString()</script>')
            report=reader.check_site(site,root/'evidence',mode='nightly',pages=[{'type':'front','path':'/'}],
                widths=(390,),themes=('light',),interactions=False,now=datetime(2026,12,23,14,30,tzinfo=timezone.utc))
            self.assertTrue(report['ok'],report['findings'])
            self.assertTrue(report['clock'].startswith('2026-12-24'))
            self.assertTrue(report['cases'][0]['title'].startswith('2026-12-24'))
            self.assertEqual(report['source_sample'],[])

    def test_nightly_source_failure_has_page_context_and_crop(self):
        with tempfile.TemporaryDirectory(prefix='reader-nightly-source-') as tmp:
            root=Path(tmp);site=root/'site';site.mkdir()
            (site/'index.html').write_text('<!doctype html><style>body{background:white;color:#111}</style><main><p>Lähde: <a href="https://source.example/missing">Alkuperäinen tiedote</a></p></main>')
            with patch.object(reader,'source_sample',return_value=[{'url':'https://source.example/missing','ok':False,'status':404}]):
                report=reader.check_site(site,root/'evidence',mode='nightly',pages=[{'type':'front','path':'/'}],
                    widths=(390,),themes=('light',),interactions=False,now=datetime(2026,12,23,14,30,tzinfo=timezone.utc))
            finding=next(f for f in report['findings'] if f['rule']=='source-unavailable')
            self.assertTrue(report['ok'])
            self.assertTrue(report['alerts'])
            self.assertEqual(finding['page'],'/')
            self.assertEqual(finding['width'],390)
            self.assertTrue(Path(finding['screenshot']).is_file())

    def test_nightly_refuses_next_event_that_ended_earlier_tomorrow(self):
        with tempfile.TemporaryDirectory(prefix='reader-nightly-date-') as tmp:
            root=Path(tmp);site=root/'site';site.mkdir()
            (site/'index.html').write_text('<!doctype html><meta charset="utf-8"><style>body{background:white;color:#111}</style><main><p>Seuraava täysikuu on 24.12.2026 klo 03.28 Suomen aikaa.</p></main>')
            report=reader.check_site(site,root/'evidence',mode='nightly',pages=[{'type':'front','path':'/'}],
                widths=(390,),themes=('light',),interactions=False,now=datetime(2026,12,23,14,30,tzinfo=timezone.utc))
            self.assertTrue(report['ok'])
            self.assertTrue(any(f['rule']=='expired-promise' for f in report['alerts']))
            self.assertIn('expired-promise',{f['rule'] for f in report['findings']})


class RenderedFixtures(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not Path(reader.CHROMIUM).is_file():
            raise unittest.SkipTest('Configured Chromium is not installed')
        cls.tmp = tempfile.TemporaryDirectory(prefix='reader-fixtures-')
        cls.root = Path(cls.tmp.name)
        cls.server = reader.serve(cls.root)
        cls.base = cls.server.__enter__()
        cls.browser = reader.chromium()
        cls.cdp = cls.browser.__enter__()

    @classmethod
    def tearDownClass(cls):
        cls.browser.__exit__(None,None,None)
        cls.server.__exit__(None,None,None)
        cls.tmp.cleanup()

    def measure(self, body, css='', width=390, theme='light', media='screen'):
        (self.root/'index.html').write_text('<!doctype html><meta charset="utf-8"><style>'
            'body{margin:0;background:white;color:#111;font:16px sans-serif}main{padding:10px}'
            'button,a.block{display:block;min-width:44px;min-height:44px}'+css+'</style><main>'+body+'</main>')
        reader.navigate(self.cdp,self.base+'/',width,theme,media)
        return self.cdp.evaluate(reader.RULES)

    def rules(self, *args, **kwargs):
        return {f['rule'] for f in self.measure(*args, **kwargs)['findings']}

    def test_readable_page_passes(self):
        self.assertEqual(self.rules('<h1>Uutinen</h1><p>Tavallinen luettava kappale.</p>'), set())

    def test_visibility_versus_deliberate_disclosure(self):
        self.assertIn('hidden-text', self.rules('<p>Piilotettu sisältö</p>','p{display:none}'))
        self.assertIn('hidden-text', self.rules('<p>Piilotettu sisältö</p>','p{font-size:0}'))
        self.assertNotIn('hidden-text', self.rules('<details><summary>Avaa teksti</summary><p>Lisätiedot</p></details>'))

    def test_overflow_clipping_and_word_fragments(self):
        self.assertIn('sideways-overflow', self.rules('<p>Leveä kappale</p>', 'p{width:900px}'))
        self.assertIn('clipped-text', self.rules('<div><p>Katkaistu pitkä teksti toisella rivillä</p></div>',
            'main>div{height:5px;overflow:hidden}'))
        self.assertIn('fragmented-words', self.rules('<p>Asukasluku Helsinki</p>', 'p{width:18px;overflow-wrap:anywhere}'))

    def test_a_word_hyphenated_once_is_not_fragmented(self):
        # 25.12.2026: "nor-mally" on two lines has three boxes (the hyphen is one) and stopped a release.
        css='p{overflow-wrap:break-word;hyphens:auto;line-height:1.8}'
        body=''.join(f'<p lang="en" style="width:{width}px">Boxing Day: most supermarkets are open. Alko opens only the '
                     'stores that are normally open on Sundays.</p>' for width in range(180,320,6))
        self.assertNotIn('fragmented-words', self.rules(body, css))
        self.assertIn('fragmented-words', self.rules('<p lang="en" style="width:18px">normally</p>', css))

    def test_contrast_surfaces_and_links(self):
        self.assertIn('contrast', self.rules('<p>Harmaa teksti</p>', 'p{color:#aaa}'))
        self.assertIn('contrast',self.rules('<div><p>Häivytetty teksti</p></div>','main>div{opacity:.2}'))
        self.assertIn('contrast',self.rules('<input value="Hakusana">','input{color:#aaa;background:white}'))
        self.assertIn('contrast',self.rules('<input placeholder="Kirjoita hakusana">','input{background:white}input::placeholder{color:#aaa;opacity:1}'))
        self.assertIn('contrast',self.rules('<select><option>Helsinki</option></select>','select{color:#aaa;background:white}'))
        gradient=self.rules('<p>Gradientin päällä oleva teksti</p>','p{background:linear-gradient(white,#eee)}')
        self.assertIn('contrast-unmeasured',gradient)
        self.assertIn('surface-unmeasured',gradient)
        self.assertIn('contrast-unmeasured',self.rules('<div><p>Suodatettu teksti</p></div>','main>div{filter:contrast(.1)}'))
        picture='<div><img width="200" height="200" src="data:image/svg+xml,%3Csvg xmlns=\'http://www.w3.org/2000/svg\' width=\'200\' height=\'200\'%3E%3Crect width=\'200\' height=\'200\' fill=\'black\'/%3E%3C/svg%3E"><p>Luettava laatikko</p></div>'
        self.assertNotIn('contrast-unmeasured',self.rules(picture,'main>div{position:relative}p{position:absolute;top:20px;left:20px;width:150px;background:white}'))
        self.assertIn('nonwhite-light-surface', self.rules('<p>Kermainen laatikko</p>', 'p{background:#fffdf9}'))
        self.assertIn('nonwhite-light-surface', self.rules('<p>Lähes valkoinen laatikko</p>', 'p{background:#fefefe}'))
        self.assertIn('nonwhite-light-surface', self.rules('<p>Läpikuultava laatikko</p>', 'p{background:rgba(0,0,0,.1)}'))
        self.assertIn('nonwhite-light-surface',self.rules('<p>Häivytetty sininen laatikko</p>','p{background:#071329;opacity:.5}'))
        self.assertIn('light-dark-surface', self.rules('<p>Valkoinen laatikko</p>', theme='dark'))
        background=self.measure('<p>Luettava sivu</p>','body{background:#fffdf9}')
        self.assertIn('body',{s['selector'] for f in background['findings'] if f['rule']=='nonwhite-light-surface' for s in f['samples']})
        self.assertIn('indistinguishable-link', self.rules('<p>Lue <a href="/">täältä lisää</a>.</p>', 'a{color:inherit;text-decoration:none}'))

    def test_tap_targets_and_images(self):
        self.assertIn('small-target', self.rules('<button>X</button>', 'button{min-width:0;min-height:0}'))
        self.assertIn('broken-image', self.rules('<img src="/does-not-exist.png" alt="Kuva">'))
        self.assertNotIn('clipped-control',self.rules('<input value="Pitkä käyttäjän kirjoittama hakusana">','input{width:50px}'))

    def test_inaccessible_and_print_tables(self):
        body='<div><table><tr><th>Kunta</th><th>Veroprosentti</th></tr><tr><td>Helsinki</td><td>5,3 %</td></tr></table></div>'
        self.assertIn('inaccessible-table', self.rules(body, 'main>div{overflow:auto}table{width:900px}'))
        accessible=body.replace('<div>','<div tabindex="0" role="region" aria-label="Vieritä taulukkoa">')
        self.assertNotIn('inaccessible-table', self.rules(accessible,'main>div{overflow:auto}table{width:900px}'))
        measured=self.measure(accessible*8,'main>div{overflow:auto}table{width:900px}')
        self.assertEqual(len(measured['tables']),8)
        self.assertTrue(all(t.get('input_template') for t in measured['tables']))
        problems,checked=reader.table_input(self.cdp,measured['tables'],representative=True)
        self.assertEqual(problems,[]);self.assertEqual(checked,1)
        self.assertIn('print-clipped-table', self.rules(accessible,'main>div{overflow:hidden}table{width:900px}',media='print'))
        self.assertIn('print-hidden-table',self.rules(body,'@media print{table{display:none}}',media='print'))
        closed='<details><summary>Lisärivit</summary>'+body+'</details>'
        self.assertNotIn('inaccessible-table',self.rules(closed))
        self.assertIn('print-hidden-table',self.rules(closed,media='print'))
        # Shop hours may be left off paper only while the paper says how to print one town.
        towns=lambda how:'<section class="guide-shop-hours">'+how+'<div class="guide-print-omit">'+body+'</div></section>'
        omit='@media print{.guide-print-omit{display:none}}'
        note='<p class="guide-print-note">Valitse sivulla paikkakunta ennen tulostamista.</p>'
        self.assertNotIn('print-hidden-table',self.rules(towns(note),omit,media='print'))
        self.assertIn('print-hidden-table',self.rules(towns(''),omit,media='print'))
        self.assertIn('print-hidden-table',self.rules(towns(note)+body,omit+'@media print{section+*{display:none}}',media='print'))
        # The same omission is not an unreadable page; hiding it silently, or hiding anything else, still is.
        long=lambda how:'<section class="guide-shop-hours">'+how+'<div class="guide-print-omit"><p>'+('Kaupan aukioloajat. '*40)+'</p></div></section><p>Muu teksti luetaan paperilta.</p>'
        self.assertNotIn('unreadable-page',self.rules(long(note),omit,media='print'))
        self.assertIn('unreadable-page',self.rules(long(''),omit,media='print'))
        self.assertIn('unreadable-page',self.rules(long(note),omit.replace('print{','screen{')))
        self.assertIn('unreadable-page',self.rules(long(note)+'<p class="gone">'+('Jouluaaton ohjelma. '*40)+'</p>',omit+'@media print{.gone{display:none}}',media='print'))
        self.assertIn('print-hidden-row',self.rules(body,'@media print{tr:last-child{display:none}}',media='print'))
        self.assertIn('print-hidden-cell',self.rules(body,'@media print{td:last-child{display:none}}',media='print'))
        self.assertIn('inaccessible-table',self.rules(body,'td:last-child{display:none}'))
        self.assertIn('print-hidden-text',self.rules(body,'@media print{td{font-size:0}}',media='print'))
        pseudo=body.replace('<div>','<div tabindex="0" role="region" aria-label="Taulukko">')
        self.assertNotIn('inaccessible-table',self.rules(pseudo,'main>div{overflow:auto}table{width:900px}main>div::before{content:"Vieritä taulukkoa"}'))

    def test_focus_revealed_skip_link_is_a_working_control(self):
        (self.root/'index.html').write_text('<!doctype html><style>body{background:white;color:#111}.skip{position:absolute;left:-999px}.skip:focus{left:10px}</style><a class="skip" href="#content">Siirry sisältöön</a><main id="content" tabindex="-1"><p>Teksti</p></main>')
        reader.navigate(self.cdp,self.base+'/',390,'light')
        self.assertNotIn('clipped-text',{f['rule'] for f in self.cdp.evaluate(reader.RULES)['findings']})
        reader.key(self.cdp,'Tab')
        self.assertTrue(self.cdp.evaluate("document.activeElement.matches('a.skip')&&document.activeElement.getBoundingClientRect().left>=0"))

    def test_promises_sections_and_counts(self):
        self.assertIn('empty-section', self.rules('<section><h2>Otsikko</h2></section>'))
        self.assertIn('empty-section', self.rules('<section><h2>Otsikko</h2><p></p></section>'))
        self.assertIn('short-list', self.rules('<p>4 uutislähdettä</p><ol><li>Yksi</li></ol>'))
        self.assertIn('short-list', self.rules('<p>2 uutislähdettä</p><ol><li>Yksi</li><li hidden>Toinen</li></ol>'))
        self.assertIn('unsupported-warning-promise', self.rules('<p>Ei voimassa olevia säävaroituksia alueella.</p>'))

    def test_script_error_is_captured(self):
        self.measure('<p>Teksti</p><script>throw new Error("fixture crash")</script>')
        self.assertTrue(self.cdp.errors)

    def test_open_dialog_is_measured_before_it_closes(self):
        self.measure('<p>Ulkopuolinen teksti</p><dialog id="fixture-dialog" open><p>Harmaa dialogiteksti</p></dialog>',
            'p{color:#aaa}dialog{background:white}')
        findings=reader.scoped_findings(self.cdp,'#fixture-dialog','consent-open')
        self.assertIn('contrast',{f['rule'] for f in findings})
        self.assertTrue(all(f['state']=='consent-open' for f in findings))
        self.assertTrue(all('dialog' in s['selector'] for f in findings for s in f['samples']))

    def test_open_surface_excludes_text_behind_its_backing(self):
        measured=self.measure('<p id="behind">Taustalla oleva teksti</p><dialog id="fixture-dialog" open><p>Dialogin oma teksti</p></dialog>',
            '#behind,dialog{position:absolute;top:20px;left:20px;margin:0;padding:0;border:0}dialog p{margin:0}')
        self.assertIn('overlapping-text',{f['rule'] for f in measured['findings']})
        findings=reader.scoped_findings(self.cdp,'#fixture-dialog','consent-open')
        self.assertNotIn('overlapping-text',{f['rule'] for f in findings})

    def test_pointer_uses_a_wrapped_links_real_text_fragment(self):
        self.measure('<a href="#target">Pitkä ensimmäinen rivi lyhyt</a><h2 id="target">Valmis</h2>',
            'main{width:200px;line-height:40px}')
        reader.pointer(self.cdp,'main a')
        self.assertEqual(self.cdp.evaluate('location.hash'),'#target')

    def test_custom_disclosure_must_actually_work(self):
        self.measure('<button aria-controls="hidden">Näytä</button><p id="hidden" hidden>Lisätiedot</p>')
        failures, _ = reader.interaction(self.cdp, {'type':'fixture'},390)
        self.assertIn('control-disclosures', {f['rule'] for f in failures})
        self.measure('<button aria-controls="hidden" onclick="document.getElementById(\'hidden\').hidden=!document.getElementById(\'hidden\').hidden">Näytä</button><p id="hidden" hidden>Lisätiedot</p>')
        failures, _ = reader.interaction(self.cdp, {'type':'fixture'},390)
        self.assertNotIn('control-disclosures', {f['rule'] for f in failures})

    def test_unrelated_text_overlap(self):
        self.assertIn('overlapping-text', self.rules('<div>Ensimmäinen teksti</div><div>Toinen teksti</div>',
            'main>div{position:absolute;top:20px;left:20px}'))



class LiveDiscovery(unittest.TestCase):
    def test_live_discovery_includes_noindex_navigation_and_search_forms(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            (root/'index.html').write_text('<main><a href="/tietosuoja/">Tietosuoja</a><form data-first-party-action="/haku/"></form></main>')
            (root/'tietosuoja').mkdir();(root/'tietosuoja/index.html').write_text('<main><h1>Tietosuoja</h1></main>')
            with reader.serve(root) as base:
                (root/'sitemap.xml').write_text('<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"><url><loc>'+base+'/</loc></url></urlset>')
                pages=reader.discover(base)
            self.assertTrue(any(p['type']=='search-results' for p in pages))
            self.assertTrue(any(p['type']=='search-empty' for p in pages))
            self.assertTrue(any(p['type']=='info' and p['path']=='/tietosuoja/' for p in pages))



class RevisedRenderedRules(unittest.TestCase):
    setUpClass=classmethod(RenderedFixtures.setUpClass.__func__)
    tearDownClass=classmethod(RenderedFixtures.tearDownClass.__func__)
    measure=RenderedFixtures.measure
    rules=RenderedFixtures.rules
    def test_requested_town_hash_is_preserved_by_native_picker_check(self):
        body='<select id="oma-kunta-select"><option value="">Valitse</option><option value="a">Akaa</option><option value="b">Bravo</option><option value="c">Charlie</option></select><button id="oma-kunta-go">Näytä</button><section id="oma-kunta-card">Kunnan tiedot näkyvät tässä.</section><script>const s=document.querySelector("select");s.value=location.hash.slice(1)||"";document.querySelector("button").onclick=()=>document.querySelector("section").textContent="Valitun kunnan tiedot: "+s.value</script>'
        self.measure(body)
        reader.navigate(self.cdp,self.base+'/#b',390,'light')
        failures,records=reader.interaction(self.cdp,{'type':'municipality-town'},390,representative=True)
        self.assertEqual(failures,[])
        action=next(r for r in records if r['control']=='municipality-picker')
        self.assertEqual(action['selected_town'],'b')
        self.assertTrue(self.cdp.evaluate("document.querySelector('#oma-kunta-card').innerText.endsWith('b')"))

    def test_release_native_disclosure_sample_checks_both_ends(self):
        body=''.join('<details id="item-'+str(i)+'"><summary>Lisärivit</summary><p>Luettava lisätieto.</p></details>' for i in range(8))
        self.measure(body)
        failures,records=reader.interaction(self.cdp,{'type':'fixture'},390,representative=True)
        self.assertEqual(failures,[])
        counts=next(r for r in records if r['control']=='disclosures')
        self.assertEqual(counts['native_disclosures_found'],8)
        self.assertEqual(counts['native_disclosures_checked'],2)
        self.assertEqual(self.cdp.evaluate("document.querySelectorAll('details[open]').length"),0)
        broken=body+'<script>document.addEventListener("click",e=>{if(e.target.closest("#item-7"))e.preventDefault()},true)</script>'
        self.measure(broken)
        failures,_=reader.interaction(self.cdp,{'type':'fixture'},390,representative=True)
        self.assertIn('control-disclosures',{f['rule'] for f in failures})

    def test_components_ignore_story_text_count_ids_and_order(self):
        a=self.measure('<section class="deck"><a class="headline" id="town-helsinki" href="/uutiset/a/">Yksi</a></section>','a{color:inherit;text-decoration:none}')
        b=self.measure('<section class="deck"><a class="headline" id="town-ii" href="/uutiset/b/">Toinen uutinen</a><a class="headline" href="/uutiset/c/">Kolmas</a></section>','a{color:inherit;text-decoration:none}')
        x=next(f for f in a['findings'] if f['rule']=='small-target')
        y=next(f for f in b['findings'] if f['rule']=='small-target')
        self.assertEqual(x['component'],y['component'])
        self.assertNotIn('nth-',x['component']);self.assertNotIn('town-',x['component'])

    def test_responsive_duplicate_text_and_target_are_visible_elsewhere(self):
        rules=self.rules('<p class="mobile">Sama luettava teksti</p><p class="desktop">Sama luettava teksti</p>', '.desktop{display:none}')
        self.assertNotIn('hidden-text',rules)
        rules=self.rules('<a href="/uutiset/a/">Otsikko</a><a class="desktop" href="/uutiset/a/">Toinen otsikko</a>', '.desktop{display:none}')
        self.assertNotIn('hidden-text',rules)

    def test_short_card_clamp_is_accepted_but_other_clipping_still_refuses(self):
        body='<article class="portal-row-card"><p>'+('Lyhyt korttitiivistelmä. '*15)+'</p></article>'
        self.assertNotIn('clipped-text',self.rules(body,'p{display:-webkit-box;-webkit-box-orient:vertical;-webkit-line-clamp:2;overflow:hidden}'))
        self.assertIn('clipped-text',self.rules(body,'p{height:5px;overflow:hidden}'))
        heading=body.replace('<p>','<h3>').replace('</p>','</h3>')
        self.assertIn('clipped-text',self.rules(heading,'h3{display:-webkit-box;-webkit-box-orient:vertical;-webkit-line-clamp:2;overflow:hidden}'))

    def test_data_link_size_and_spacing_does_not_weaken_navigation_or_buttons(self):
        data='<ul><li><a href="/a/">Yksi</a></li><li><a href="/b/">Kaksi</a></li></ul>'
        self.assertNotIn('small-target',self.rules(data,'li{margin:12px 0}a{display:inline-block;min-height:24px;min-width:24px}'))
        self.assertIn('small-target',self.rules('<button>X</button>','button{min-width:24px;min-height:24px}'))
        self.assertIn('small-target',self.rules('<nav>'+data+'</nav>','a{display:inline-block;width:24px;height:24px}'))
        self.assertIn('small-target',self.rules(data,'li{display:inline}a{font-size:8px}'))

    def test_tap_size_is_a_screen_matter_not_a_paper_one(self):
        # 29 Dec 2026: four towns in one row of the Kela guide; on paper their web addresses wrap and the
        # stretched link boxes came too close. On screen the same row is spaced well.
        def link(address,name):
            return '<a href="https://'+address+'" rel="noopener noreferrer">'+name+'</a>'
        row=('<div class="content"><section><ul><li><strong>'
            +link('www.posio.fi/vauvaraha/','Posio')+', '
            +link('www.sodankyla.fi/vapaa-aika-ja-hyvinvointi/sodankylan-perhekeskus/vauvaraha/','Sodankylä')+', '
            +link('www.outokummunkaupunki.fi/kasvatus-ja-koulutus/vauvaraha/','Outokumpu')+' ja '
            +link('vesanto.fi/kasvatus-ja-koulutus/varhaiskasvatus/vauvaraha/','Vesanto')
            +'</strong>: tammikuun loppuun mennessä</li></ul></section></div>')
        styles=Path(reader.__file__).parents[1]/'static/styles'
        css=(styles/'01-base.css').read_text()+(styles/'05-guides.css').read_text()+'main{max-width:680px}'
        self.assertNotIn('small-target',self.rules(row,css,1366,media='print'))
        # The addresses really are on the paper; otherwise this proves nothing.
        self.assertIn('posio.fi',self.cdp.evaluate("getComputedStyle(document.querySelector('main a'),'::after').content"))
        for width in (1366,390):
            self.assertNotIn('small-target',self.rules(row,css,width))
        crowded='main li{line-height:1!important}main a{font-size:9px!important;display:inline-block;width:14px;overflow:hidden}'
        self.assertIn('small-target',self.rules(row,css+crowded,390))
        # The other checks on controls still look at paper.
        self.assertIn('contrast',self.rules('<button>Tulosta</button>','button{color:#ccc!important;background:#fff!important}',media='print'))

    def test_reviewed_footer_has_exact_colors_and_scope(self):
        self.assertNotIn('nonwhite-light-surface',self.rules('<footer class="site-footer">Alatunniste</footer>','footer{background:rgb(16,17,20);color:white}'))
        self.assertIn('nonwhite-light-surface',self.rules('<footer class="site-footer">Alatunniste</footer>','footer{background:#fffdf9}'))
        self.assertIn('nonwhite-light-surface',self.rules('<section>Laatikko</section>','section{background:rgb(16,17,20);color:white}'))

    def test_warning_row_is_headline_only_by_design_but_other_rows_are_still_measured(self):
        # 26 Dec 2026: the first warning among the newest stories woke the fixer; the page was fine.
        warning=('<article class="portal-feed-item portal-feed-item--no-image portal-alert-row"><div class="portal-feed-item__body">'
            '<p class="portal-feed-item__meta"><a href="/categories/kotimaa/">Kotimaa</a> 25.12.2026 klo 20.01</p>'
            '<h2><span class="portal-alert-label">Sää</span> <a href="/uutiset/huonon-ajokelin-riski/">Huonon ajokelin riski 16 alueella maanantaista tiistaihin</a></h2>'
            '<p>Lumi- tai räntäsade voi heikentää ajokeliä paikoin maan keski- ja pohjoisosassa joulun jälkeisen viikon alussa.</p></div></article>')
        story=('<article class="portal-feed-item"><div class="portal-feed-item__body"><p class="portal-feed-item__meta">25.12.2026 klo 13.31</p>'
            '<h2><a href="/uutiset/imatran-laskutustietoja/">Imatran laskutustietoja on voinut vuotaa</a></h2>'
            '<p>Imatran kaupungin laskutustietoja on voinut päätyä ulkopuolisille.</p></div></article>')
        css=(Path(reader.__file__).parents[1]/'static/styles/03-cards.css').read_text()
        def hidden(body,extra='',width=1366):
            return [f for f in self.measure(body,css+extra,width)['findings'] if f['rule']=='hidden-text']
        self.assertEqual(hidden(warning+story),[])
        self.assertFalse(self.cdp.evaluate("document.querySelector('.portal-alert-row h2+p').checkVisibility()"))
        # An ordinary summary that disappears is a fault, and all of the ordinary rows share it.
        lost=hidden(warning+story,'.portal-feed-item h2+p{display:none!important}')
        self.assertEqual([(f['count'],f['opportunities'],f['samples'][0]['text'][:6]) for f in lost],[(1,1,'Imatra')])
        # On phones summaries stay hidden; the share is the same with and without a warning in the list.
        self.assertEqual([[(f['count'],f['opportunities']) for f in hidden(body,width=390)] for body in (story,warning+story)],[[(1,1)]]*2)
        # A warning without its headline tells the reader nothing.
        self.assertIn('Huonon ajokelin',' '.join(s['text'] for f in hidden(warning+story,'.portal-alert-row h2{display:none!important}') for s in f['samples']))

    def test_unreadable_main_refuses_but_visible_story_index_is_readable(self):
        self.assertIn('unreadable-page',self.rules('<h1>Uutinen</h1><p>'+('Piilotettu artikkeli. '*40)+'</p>','p{display:none}'))
        self.assertIn('unreadable-page',self.rules('<h1>Uutinen</h1><p>'+('Piilotettu artikkeli. '*40)+'</p>','p{font-size:0}'))
        self.assertIn('unreadable-page',self.rules('<h1>Uutinen</h1><p>'+('Piilotettu artikkeli. '*40)+'</p>','p{position:absolute;left:-2000px;width:300px}'))
        body='<article class="portal-feed-item"><h2><a href="/uutiset/a/">Luettava uutisotsikko</a></h2><p>'+('Piilotettu lyhennelmä. '*15)+'</p></article>'
        measured=self.measure(body,'p{display:none}')
        self.assertIn('hidden-text',{f['rule'] for f in measured['findings']})
        self.assertNotIn('unreadable-page',{f['rule'] for f in measured['findings']})
        self.assertIn('unreadable-page',self.rules(body,'article{display:none}'))

if __name__ == '__main__':
    unittest.main()
