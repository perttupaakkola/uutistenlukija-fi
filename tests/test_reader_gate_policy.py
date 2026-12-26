from style_support import css as stylesheet_css
"""Offline release policy checks; rendered checks run in ops.reader_browser_fixtures."""
from datetime import datetime, timezone
import json
from pathlib import Path
import tempfile
import unittest
from ops import reader_check as reader
from ops import reader_policy as policy
from ops import reader_release as planning


def row(rule='small-target', **kw):
    return dict(rule=rule,type='category',component='main .portal-feed-item > a',
                width=390,theme='light',media='screen',page='/categories/kotimaa/',
                count=2,opportunities=10,**kw)


class DifferentialGate(unittest.TestCase):
    def test_changing_text_route_and_selector_does_not_change_identity(self):
        a=row(text='Eilinen',selector='#kunta-helsinki > a:nth-of-type(3)')
        b={**a,'text':'Uusi uutinen','page':'/categories/talous/','selector':'#kunta-ii > a:nth-of-type(9)'}
        self.assertEqual(policy.identity(a),policy.identity(b))
        self.assertEqual(reader.finding_signature(a),reader.finding_signature(b))
        self.assertEqual(policy.release_decision([b],[a])[0],[])

    def test_more_content_is_not_more_component_damage(self):
        a=row();b={**a,'count':4,'opportunities':20}
        self.assertEqual(policy.release_decision([b],[a])[0],[])
        b['count']=10
        self.assertEqual(policy.release_decision([b],[a])[0][0]['refusal'],'increased-component-fault')

    def test_new_component_fault_and_worse_contrast_refuse(self):
        self.assertEqual(policy.release_decision([row()],[])[0][0]['refusal'],'new-component-fault')
        a=row('contrast',samples=[{'contrast':4.2}]);b={**a,'samples':[{'contrast':2.1}]}
        self.assertEqual(policy.release_decision([b],[a])[0][0]['refusal'],'worse-contrast')

    def test_shorter_headlines_keep_existing_layout_fault_nonblocking(self):
        layout='inline|0px|0px|16px|22px|0px|0px'
        a=row(samples=[{'layout':layout,'width':100,'height':22}]);b={**a,'count':8}
        self.assertEqual(policy.release_decision([b],[a])[0],[])
        b['samples']=[{'layout':'inline|0px|0px|10px|12px|0px|0px','width':100,'height':12}]
        self.assertEqual(policy.release_decision([b],[a])[0][0]['refusal'],'smaller-target')

    def test_wrong_current_dates_and_weekdays_always_refuse(self):
        now=datetime(2026,12,23,14,30,tzinfo=timezone.utc)
        for text in ('Tänään on 24.12.2026','Huomenna on 25.12.2026',
                     'Seuraava täysikuu on perjantaina 24.12.2026',
                     'Seuraava tapahtuma on 31.2.2027'):
            with self.subTest(text=text):
                found=reader.date_findings([{'selector':'p','box':{},'text':text}],now)
                self.assertIn('wrong-date',{f['rule'] for f in found})
        self.assertIsNone(reader.wrong_current_date('Seuraava tapahtuma on torstaina 24.12.2026',now))
        self.assertIsNone(reader.wrong_current_date('Julkaistu perjantaina 24.12.2026',now))

    def test_wall_budget_interrupts_and_restores_alarm(self):
        import signal
        import time
        previous=signal.getsignal(signal.SIGALRM)
        with self.assertRaises(reader.ReleaseDeadline):
            with reader.release_budget(.01):time.sleep(.1)
        self.assertEqual(signal.getsignal(signal.SIGALRM),previous)
        self.assertEqual(signal.getitimer(signal.ITIMER_REAL),(0.,0.))

    def test_changed_shared_code_covers_components_without_repeating_pages(self):
        html='<link rel="stylesheet" href="/assets/site.css"><main>Luettava</main>'
        pages=[{'type':'guide','path':'/a/'},{'type':'guide','path':'/b/'}]
        def read(file):return b'body{background:white}' if file.endswith('.css') else html.encode()
        def after(file):return b'body{background:cream}' if file.endswith('.css') else html.encode()
        selected,skipped=planning.representatives(pages,after,pages,read)
        self.assertEqual(len(selected),1);self.assertEqual(len(skipped),1)
        def extra(file):return after(file).replace(b'<main>',b'<main class="unique-guide">') if file=='b/index.html' else after(file)
        selected,_=planning.representatives(pages,extra,pages,read)
        self.assertEqual(len(selected),2)

    def test_shared_module_is_sampled_per_type_and_unique_module_gets_coverage(self):
        pages=[{'type':'guide','path':'/a/'},{'type':'guide','path':'/b/'}]
        def read(file):
            if file.endswith('.css'):return b'body{background:white}'
            if file=='unique.js':return b'old()'
            return ('<link rel="stylesheet" href="/main.css"><main>Guide</main>'+('<script src="/unique.js"></script>' if file=='b/index.html' else '')).encode()
        def after_shared(file):return b'body{background:white;color:black}' if file.endswith('.css') else read(file)
        selected,skipped=planning.representatives(pages,after_shared,pages,read)
        self.assertEqual(len(selected),1);self.assertEqual(len(skipped),1)
        def after_unique(file):return b'new()' if file=='unique.js' else after_shared(file)
        selected,_=planning.representatives(pages,after_unique,pages,read)
        self.assertEqual(len(selected),2)
        self.assertEqual(planning.module_states(({'mvp-assets/versioned/aaa/main.css':'x'},{'mvp-assets/versioned/bbb/main.css':'y'})),{('mvp-assets/main.css','x','y')})

    def test_severe_fault_is_refused_unless_readers_already_have_it_on_that_page(self):
        # A fault already live is not this release's doing. Refusing it would block every other
        # repair until it is gone; the nightly report keeps alerting about it instead.
        for rule in (*policy.ALWAYS,'control-menu','control-search-back'):
            with self.subTest(rule=rule):
                a=row(rule)
                refused,remaining=policy.release_decision([a],[a])
                if rule in policy.UNMEASURED:
                    self.assertEqual(refused[0]['refusal'],'severe');continue
                self.assertEqual(refused,[]);self.assertTrue(remaining[0]['already_live'])
                self.assertEqual(policy.release_decision([a],[])[0][0]['refusal'],'severe')
                elsewhere={**a,'page':'/categories/talous/'}
                self.assertEqual(policy.release_decision([a],[elsewhere])[0][0]['refusal'],'severe')
                self.assertEqual(policy.release_decision([{**a,'count':3}],[a])[0][0]['refusal'],'severe')

    def test_nightly_reach_order_and_only_new_or_severe_alert(self):
        old=row();new={**old,'page':'/categories/talous/'}
        severe=row('script-error');one=row('oversized-image')
        groups,alerts=policy.nightly_summary([old,new,severe,one],[old])
        self.assertEqual(groups[0]['affected_pages'],2)
        self.assertEqual({f['rule'] for f in alerts},{'script-error','oversized-image'})

    def test_design_has_scoped_reasons_without_expiry_or_text(self):
        doc=reader.DESIGN
        for entry in doc['entries']:
            self.assertTrue(entry['reason']);self.assertTrue(entry['selector']);self.assertTrue(entry['rules'])
            self.assertNotIn('expires',entry);self.assertNotIn('signature',entry)
        self.assertEqual(len(doc['entries']),6)
        # Only one entry may approve hidden text, and only for warning rows.
        self.assertEqual([e['selector'] for e in doc['entries'] if 'hidden-text' in e['rules']],
                         ['.portal-alert-row .portal-feed-item__body>p:not(.portal-feed-item__meta)'])

    def test_every_section_colour_of_the_lead_label_is_approved_and_nothing_else(self):
        # 23 Dec: a weather story led the front page and its blue label counted as a non-white area.
        # A change of lead between sections would have refused a sound release.
        import re
        css=stylesheet_css()
        used={'rgb(%d, %d, %d)'%tuple(int(c[i:i+2],16) for i in (0,2,4)) for c in re.findall(
            r'\.portal-lead__category--\w+[^{]*\{\s*--category-accent-light:\s*#([0-9a-fA-F]{6})',css)}
        entry=next(e for e in reader.DESIGN['entries'] if e['selector']=='.portal-lead__category')
        self.assertGreaterEqual(len(used),7)
        self.assertEqual(set(entry['colors']),used)

    def test_release_nightly_and_development_do_not_share_a_browser_slot(self):
        from unittest.mock import patch
        paths=set()
        for name in ('release','nightly',None):
            with patch.dict('os.environ',{'UUTIS_READER_SLOT':name} if name else {},clear=False):
                if not name:reader.os.environ.pop('UUTIS_READER_SLOT',None)
                paths.add(reader.slot_path())
        self.assertEqual(len(paths),3)
        with patch.dict('os.environ',{'UUTIS_READER_SLOT':'../etc/x'}),self.assertRaises(ValueError):reader.slot_path()

    def test_nightly_never_blocks_even_checker_failure(self):
        with tempfile.TemporaryDirectory() as tmp:
            report=reader.check_site('/unavailable',Path(tmp)/'out',mode='nightly')
            self.assertTrue(report['ok']);self.assertFalse(report['complete'])
            self.assertTrue(report['alerts']);self.assertEqual(report['refused'],0)

    def test_release_requires_live_baseline_and_disallows_dated_waiver(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/'site';root.mkdir();(root/'index.html').write_text('<main>Luettava</main>')
            report=reader.check_release(root,Path(tmp)/'out')
            self.assertFalse(report['ok'])
            self.assertIn('requires',report['findings'][0]['message'])
            with self.assertRaises(TypeError):
                reader.check_site(root,Path(tmp)/'waiver',mode='release',allowlist='anything')

    def test_shell_planner_ignores_repeated_rows_but_detects_one_guide_style(self):
        html='<main class="guide"><table><tr><td>Helsinki</td></tr></table></main>'
        newer=html.replace('</table>','<tr><td>Ii</td></tr></table>')
        self.assertEqual(planning.Shell(html).fingerprint(),planning.Shell(newer).fingerprint())
        pages=[{'type':'guide','path':'/a/'},{'type':'guide','path':'/b/'}]
        baseline=lambda file:html.encode()
        selected,skipped=planning.representatives(pages,lambda file:(newer if file=='b/index.html' else html).encode(),pages,baseline)
        self.assertEqual(len(selected),1);self.assertEqual(len(skipped),1)
        selected,_=planning.representatives(pages,lambda file:(html+'<style>table{display:none}</style>').encode(),pages,baseline)
        self.assertEqual(len(selected),2)

    def test_expected_404_body_is_read_only_when_explicitly_requested(self):
        import io
        import urllib.error
        from unittest.mock import patch
        body=b'<main>Expected missing-page explanation</main>'
        def missing(*args,**kwargs):
            raise urllib.error.HTTPError('http://fixture/404.html',404,'Missing',{},io.BytesIO(body))
        with patch.object(reader.urllib.request,'urlopen',side_effect=missing):
            self.assertEqual(reader.fetch('http://fixture/404.html',allow_404=True),body)
            with self.assertRaises(urllib.error.HTTPError):reader.fetch('http://fixture/missing/')

    def test_release_plan_includes_both_table_and_picker_capabilities(self):
        pages=[{'type':'guide','path':'/a/','tables':True},
               {'type':'guide','path':'/b/','tables':True,'picker':True}]
        read=lambda file:b'<main>Readable</main>'
        chosen,_=planning.representatives(pages,read,pages,read)
        self.assertEqual(len(chosen),2)
        self.assertIn('picker',chosen[1]['selection_reason'])

    def test_expanded_scope_reuses_complete_pages_and_retains_the_pool(self):
        pages=[{'type':'guide','path':'/a/'},{'type':'guide','path':'/b/'}]
        def case(page,w,t):
            return {'id':page['path']+str(w)+t,'requested_page':page['path'],'page':page['path'],'type':'guide','width':w,'theme':t,'media':'screen'}
        first=[case(pages[0],w,t) for w,t,m in reader.case_variants(pages[0],profile='release')]
        finding={**first[0],'rule':'small-target'}
        missing,reused,found=planning.reuse_measurements(pages,{'cases':first,'findings':[finding]},lambda p:reader.case_variants(p,profile='release'))
        self.assertEqual(missing,[pages[1]]);self.assertEqual(len(reused),3);self.assertEqual(found,[finding])
        second=[case(pages[1],w,t) for w,t,m in reader.case_variants(pages[1],profile='release')]
        pool=planning.merge_measurements({'cases':first,'findings':[finding]},second,[])
        self.assertEqual(len(pool['cases']),6);self.assertEqual(pool['findings'],[finding])
        self.assertEqual(planning.reuse_measurements(pages,pool,lambda p:reader.case_variants(p,profile='release'))[0],[])
        broken={'cases':first[:-1],'findings':[finding]}
        self.assertEqual(planning.reuse_measurements(pages,broken,lambda p:reader.case_variants(p,profile='release'))[0],pages)
        # A duplicate variant cannot stand in for the missing dark variant.
        broken['cases']=[first[0],first[0],first[1]]
        self.assertEqual(planning.reuse_measurements(pages,broken,lambda p:reader.case_variants(p,profile='release'))[0],pages)

    def test_cache_binds_exact_inputs_and_corrupt_entry_misses(self):
        with tempfile.TemporaryDirectory() as tmp:
            a=planning.measurement_key([],None,'2026-12-23','rules','chromium')
            b=planning.measurement_key([],None,'2026-12-24','rules','chromium')
            self.assertNotEqual(a,b)
            planning.save_cache(tmp,a,{'cases':[],'findings':[]})
            self.assertIsNotNone(planning.load_cache(tmp,a));self.assertIsNone(planning.load_cache(tmp,b))
            (Path(tmp)/(a+'.json')).write_text('{')
            self.assertIsNone(planning.load_cache(tmp,a))
