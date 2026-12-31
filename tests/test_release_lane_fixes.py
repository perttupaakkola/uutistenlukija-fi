"""Review regressions; every mutation targets disposable source/state only."""
import contextlib
import io
import json
from pathlib import Path
import sqlite3
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from ops import rehearse, release, ship, run_released
from ops.browser_check import check_metrics, BrowserFailure


class ReviewRegressions(unittest.TestCase):
    def test_editorial_and_single_source_errors_are_notes(self):
        errors = [dict(provider='epressi', stage='filtering', error='ValueError: association or foundation'),
                  dict(provider='nasa-modis', stage='discovery', error='URLError: refused')]
        verdict = ship.tick_ok({'exit_code': 0, 'result': {'status': 'idle', 'source_errors': errors}})
        self.assertEqual(verdict['decision'], 'accept')
        self.assertEqual(verdict['notes'], errors)

    def test_normal_checkpoint_ticks_are_healthy_and_busy_waits(self):
        for status in ('preparation_continues', 'dispatch_retry', 'ref_update_retry',
                       'dispatched', 'deploying', 'awaiting_dispatch_visibility'):
            with self.subTest(status=status):
                self.assertEqual(ship.tick_ok({'exit_code': 0, 'result': {'status': status}})['decision'], 'accept')
        self.assertEqual(ship.tick_ok({'exit_code': 0, 'result': {'status': 'busy'}})['decision'], 'wait')

    def test_own_exceptions_and_policy_refusals_fail_even_in_sources(self):
        for message in ('ImportError: missing', 'AttributeError: x', 'KeyError: x', 'TypeError: x',
                        'NameError: x', 'SyntaxError: x', 'ValueError: Missing exact text-only policy'):
            with self.subTest(message=message), self.assertRaises(RuntimeError):
                ship.tick_ok({'exit_code': 0, 'result': {'status': 'idle', 'source_errors': [
                    dict(provider='stat', stage='filtering', error=message)]}})

    def test_all_previously_working_sources_failing_is_refused(self):
        receipt = {'exit_code': 0, 'result': {'status': 'idle', 'source_health': {'a': False, 'b': False}}}
        with self.assertRaisesRegex(RuntimeError, 'all.*sources'):
            ship.tick_ok(receipt, baseline={'a': True, 'b': True})

    def test_dark_rule_is_explicit_and_checks_large_white_boxes(self):
        valid = dict(width=390, scrollWidth=390, background='rgb(16, 18, 20)',
                     rootBackground='rgb(16, 18, 20)', brokenImages=[], whiteBoxes=[])
        check_metrics(valid, [], 'dark', theme='dark')
        with self.assertRaisesRegex(BrowserFailure, 'white boxes'):
            check_metrics(dict(valid, whiteBoxes=['main']), [], 'dark', theme='dark')
        with self.assertRaisesRegex(BrowserFailure, 'not dark'):
            check_metrics(dict(valid, background='rgb(255, 255, 255)'), [], 'dark', theme='dark')

    def test_fence_ignores_finished_rows_weather_and_inflight_content_but_binds_policy(self):
        with tempfile.TemporaryDirectory() as tmp:
            state = Path(tmp)
            with sqlite3.connect(state/'jobs.sqlite') as db:
                db.execute('create table jobs(id,status,packet,draft)')
                db.execute("insert into jobs values(1,'ready','{\"publication_basis\":{\"policy_sha256\":\"a\"}}','old')")
                db.execute("insert into jobs values(2,'deployed','{}','old')")
            (state/'steady-state-policy.json').write_text('{}')
            before = rehearse.fingerprint(state)
            with sqlite3.connect(state/'jobs.sqlite') as db:
                db.execute("update jobs set draft='new'")
                db.execute("insert into jobs values(3,'failed','{}','done')")
            (state/'frontpage-data.json').write_text('{"weather":"new"}')
            self.assertEqual(before, rehearse.fingerprint(state))
            with sqlite3.connect(state/'jobs.sqlite') as db:
                db.execute("update jobs set packet='{\"publication_basis\":{\"policy_sha256\":\"b\"}}' where id=1")
            self.assertNotEqual(before, rehearse.fingerprint(state))

    def test_retry_option_exists(self):
        import inspect
        self.assertIn('retry', inspect.signature(ship.ship).parameters)

    def test_delta_interface_is_additive(self):
        import inspect
        self.assertIn('delta', inspect.signature(rehearse.rehearse).parameters)
        self.assertIn('changed_pages', inspect.signature(rehearse.rehearse).parameters)

# Reuse disposable fixtures without changing the existing worker's tests.
import test_release_lane_ship as fixtures
from ops import ship_source, ship_policy
from ops.content_lane import normalized


class ShippingReview(unittest.TestCase):
    setUp = fixtures.Shipping.setUp
    suite_gate = fixtures.Shipping.suite_gate
    rehearsal = fixtures.Shipping.rehearsal
    refresh = fixtures.Shipping.refresh
    run_ship = fixtures.Shipping.run_ship

    def test_changed_config_cannot_activate_with_old_state_or_policy_paths(self):
        def changed(*args):
            raw=json.loads(self.cfg.read_text());raw['state_dir']=str(self.base/'different-state')
            self.cfg.write_text(json.dumps(raw))
            return self.suite_gate(*args)
        with self.assertRaisesRegex(RuntimeError,'config changed during preparation'):
            self.run_ship(tests=changed)
        self.assertNotIn('rehearsal',self.calls)
        self.assertEqual((self.root/'current').resolve(),self.old)

    def test_exact_tested_commit_reaches_main_and_next_ship_keeps_it(self):
        first = self.run_ship()
        self.assertEqual(release.git(self.repo, 'rev-parse', 'main'), first['commit'])
        self.assertEqual((self.repo/'code.py').read_text(), 'v=2\n')
        release.git(self.repo, 'checkout', '-qb', 'second')
        (self.repo/'other.py').write_text('second\n')
        release.git(self.repo, 'add', '.'); release.git(self.repo, 'commit', '-qm', 'second')
        release.git(self.repo, 'checkout', '-q', 'main')
        result = ship.ship(self.repo, 'second', self.root, self.cfg, execute=False,
                           tests=self.suite_gate, rehearsal=self.rehearsal)
        self.assertEqual(release.git(self.repo, 'show', result['commit']+':code.py'), 'v=2')

    def test_dirty_main_refuses_promotion_and_keeps_current(self):
        (self.repo/'code.py').write_text('unsaved\n')
        with self.assertRaisesRegex(RuntimeError, 'main checkout is dirty'):
            self.run_ship()
        self.assertEqual((self.root/'current').resolve(), self.old)
        self.assertEqual((self.repo/'code.py').read_text(), 'unsaved\n')

    def test_rollback_reverts_only_failed_diff_with_later_commit_before_rollback(self):
        def later_then_bad(*a):
            (self.repo/'later.py').write_text('someone else\n')
            release.git(self.repo,'add','.'); release.git(self.repo,'commit','-qm','later writer')
            raise RuntimeError('bad candidate')
        with self.assertRaisesRegex(RuntimeError, 'bad candidate'):
            self.run_ship(observe=later_then_bad)
        self.assertEqual((self.repo/'code.py').read_text(), 'v=1\n')
        self.assertEqual((self.repo/'later.py').read_text(), 'someone else\n')
        ship_source.check_refusals(self.repo,self.root,'main')
        self.assertEqual((self.root/'current').resolve(), self.old)

    def test_rollback_then_later_commit_and_explicit_retry(self):
        def bad(*a): raise RuntimeError('temporary CDN failure')
        with self.assertRaises(RuntimeError): self.run_ship(pages=bad)
        old_journal = next((self.root/'ships').glob('*/ship.json')).read_bytes()
        (self.repo/'later.py').write_text('retained\n')
        release.git(self.repo,'add','.'); release.git(self.repo,'commit','-qm','later')
        with self.assertRaisesRegex(RuntimeError,'--retry'): self.run_ship()
        result = self.run_ship(retry='CDN recovered')
        self.assertEqual(result['phase'],'complete')
        self.assertEqual((self.repo/'code.py').read_text(),'v=2\n')
        self.assertEqual((self.repo/'later.py').read_text(),'retained\n')
        self.assertEqual(next((self.root/'ships').glob('*/ship.json')).read_bytes(),old_journal)

    def test_failed_rehearsal_new_attempt_keeps_old_journal(self):
        def bad(*a, **k): return {'ok':False,'reason':'temporary artifact missing'}
        with self.assertRaisesRegex(RuntimeError,'rehearsal failed'): self.run_ship(rehearsal=bad)
        previous = next((self.root/'ships').glob('*/ship.json')).read_bytes()
        result = self.run_ship(retry='artifact arrived')
        self.assertEqual(result['phase'],'complete')
        self.assertEqual(next((self.root/'ships').glob('*/ship.json')).read_bytes(), previous)
        self.assertEqual(self.calls.count('tests'), 1)

    def test_state_change_repeats_delta_only_and_ignores_finished_rows(self):
        calls = []
        def moving(tree, commit, config, **kwargs):
            calls.append(kwargs.get('delta',False))
            result = self.rehearsal(tree,commit,config,**kwargs)
            if len(calls)==1:
                with sqlite3.connect(self.state/'jobs.sqlite') as db:
                    db.execute("insert into jobs values(1,'ready')")
            return result
        result = self.run_ship(rehearsal=moving)
        self.assertEqual(result['phase'],'complete')
        self.assertEqual(calls,[False,True])
        self.assertEqual(self.calls.count('tests'),1)
        self.assertEqual(result['delta_attempts'],1)

    def test_ship_of_already_edited_main_is_reverted_on_failure(self):
        release.git(self.repo, 'merge', '--ff-only', 'feature')
        def bad(*a): raise RuntimeError('bad main change')
        with self.assertRaises(RuntimeError):
            ship.ship(self.repo, 'main', self.root, self.cfg, execute=True,
                      tests=self.suite_gate, rehearsal=self.rehearsal,
                      refresh_site=self.refresh, observe=lambda *a:{'status':'idle'}, pages=bad)
        self.assertEqual((self.repo/'code.py').read_text(), 'v=1\n')
        self.assertEqual((self.root/'current').resolve(), self.old)

    def test_unchanged_source_retry_does_not_revert_the_good_base(self):
        def bad(*a): raise RuntimeError('temporary network failure')
        options=dict(execute=True, tests=self.suite_gate, rehearsal=self.rehearsal,
                     refresh_site=self.refresh, observe=lambda *a:{'status':'idle'})
        with self.assertRaises(RuntimeError):
            ship.ship(self.repo,'main',self.root,self.cfg,pages=bad,**options)
        result=ship.ship(self.repo,'main',self.root,self.cfg,pages=lambda *a:{'ok':True},
                         retry='network recovered',**options)
        self.assertEqual(result['phase'],'complete')
        self.assertEqual((self.repo/'code.py').read_text(),'v=1\n')

    def test_prepared_execution_reuses_full_evidence_and_tests(self):
        self.run_ship(execute=False)
        result = self.run_ship()
        self.assertEqual(result['phase'], 'complete')
        self.assertEqual(self.calls.count('tests'), 1)
        self.assertEqual(self.calls.count('rehearsal'), 1)

    def test_non_fast_forward_is_refused(self):
        before=release.git(self.repo,'rev-parse','main')
        (self.repo/'new').write_text('later')
        release.git(self.repo,'add','.');release.git(self.repo,'commit','-qm','later')
        with self.assertRaisesRegex(RuntimeError,'non-fast-forward'):
            ship_source.promote(self.repo,'main',release.git(self.repo,'rev-parse','main'),before)

    def test_conflicting_later_change_is_preserved_and_refusal_blocks_shipping(self):
        def conflict(*a):
            (self.repo/'code.py').write_text('v=3\n')
            release.git(self.repo,'add','.');release.git(self.repo,'commit','-qm','later conflicting')
            raise RuntimeError('bad pages')
        with self.assertRaises(RuntimeError): self.run_ship(observe=conflict)
        self.assertEqual((self.repo/'code.py').read_text(),'v=3\n')
        self.assertEqual((self.root/'current').resolve(),self.old)
        with self.assertRaisesRegex(RuntimeError,'unresolved refused'):
            ship_source.check_refusals(self.repo,self.root,'main')


class LiteralLaneReview(unittest.TestCase):
    def test_short_facts_and_embedded_html_copy_qualify(self):
        self.assertEqual(normalized('ROWS=[dict(value=1)]'), normalized('ROWS=[dict(value=1.5)]'))
        for before, after in (("ROWS=[('Helsinki','9–14',2026)]", "ROWS=[('Helsinki','9–15',2027)]"),
                              ("ROWS=[dict(title='24.12.',sections=(('A','<p>24.12.</p>'),))]",
                               "ROWS=[dict(title='25.12.',sections=(('A','<p>25.12.</p>'),))]"),
                              ("WINDOWS={'/oppaat/x/':Window('x','Title','Text','2026-12-01','2026-12-27',30)}",
                               "WINDOWS={'/oppaat/x/':Window('x','Title','Text','2026-12-01','2026-12-28',30)}")):
            self.assertEqual(normalized(before), normalized(after))

    def test_markup_urls_logic_and_numbers_in_code_take_full_lane(self):
        self.assertNotEqual(normalized("ROWS=['<p class=\"x\">Text</p>']"),
                            normalized("ROWS=[\"<p class='x'>Text</p>\"]"))
        for before,after in (("ROWS=['<p>Text</p>']","ROWS=['<b>Text</b>']"),
                             ("ROWS=['https://one.invalid']","ROWS=['https://two.invalid']"),
                             ("def f(x): return x+1","def f(x): return x+2"),
                             ("def f(x): return x in ('a','b')","def f(x): return x in ('a','c')"),
                             ("ROWS=[dict(path='/a/',title='A')]","ROWS=[dict(path='/b/',title='A')]"),
                             ("ROWS=[{'status':'announced'}]","ROWS=[{'status':'cancelled','other':'x'}]")):
            self.assertNotEqual(normalized(before), normalized(after))


class EmbeddedCodeReview(unittest.TestCase):
    def test_script_and_style_literals_take_full_lane(self):
        from ops.content_lane import normalized
        for tag in ('script','style'):
            self.assertNotEqual(normalized("ROWS=['<"+tag+">run(1)</"+tag+">']"),
                                normalized("ROWS=['<"+tag+">run(2)</"+tag+">']"))

class PolicyAndWaitReview(unittest.TestCase):
    def test_only_known_digest_changes_with_review_are_derived(self):
        old={'source_policy_sha256':'old','enabled':True}
        probe={'ok':False,'diff':['source_policy_sha256'],'expected':{'source_policy_sha256':'new'}}
        self.assertEqual(ship_policy.derive(old,probe,['reviews/new.json'])['source_policy_sha256'],'new')
        self.assertEqual(old['source_policy_sha256'],'old')
        for touched in ([],['code.py']):
            with self.assertRaisesRegex(RuntimeError,'known digests'):ship_policy.derive(old,probe,touched)
        with self.assertRaises(RuntimeError):
            ship_policy.derive(old,dict(probe,diff=['enabled'],expected={'enabled':False}),['reviews/a'])

    def test_wait_announces_once_then_continues_and_stuck_wait_is_bounded(self):
        out=io.StringIO()
        with contextlib.redirect_stdout(out), patch.object(rehearse.time,'sleep'):
            rehearse.wait_for_state(unittest.mock.Mock(side_effect=[['dispatched'],['dispatched'],[]]),
                                    'artifact missing',timeout=10)
        self.assertEqual(out.getvalue().count('WAIT:'),1)
        with contextlib.redirect_stdout(io.StringIO()), self.assertRaisesRegex(RuntimeError,'stayed stuck'):
            rehearse.wait_for_state(lambda:['dispatched'],'artifact missing',timeout=0)

    def test_policy_wait_compares_old_bound_digests(self):
        self.assertTrue(ship_policy.differs({'publication_basis':{'policy_sha256':'old'}},
                                          {'text_only_policy_sha256':'new'}))
        self.assertFalse(ship_policy.differs({'publication_basis':{'policy_sha256':'new'}},
                                           {'text_only_policy_sha256':'new'}))
        self.assertTrue(ship_policy.differs({'publication_basis':{'source_policy_sha256':'old'}},
                                          {'source_policy_sha256':'new'}))
        self.assertFalse(ship_policy.differs({'publication_basis':{'source_policy_sha256':'new'}},
                                           {'source_policy_sha256':'new'}))


class RunnerOutputReview(unittest.TestCase):
    def test_runner_preserves_both_journal_streams_byte_for_byte(self):
        with tempfile.TemporaryDirectory() as tmp:
            base=Path(tmp);repo=base/'source';repo.mkdir()
            for args in (('init','-q'),('config','user.email','x@y.invalid'),('config','user.name','Test')):
                release.git(repo,*args)
            (repo/'news_mvp').mkdir()
            (repo/'news_mvp/__init__.py').write_text('')
            (repo/'news_mvp/__main__.py').write_text(
                "import os\nos.write(2,b'Bulk upload stopped after 10\\nPillow is unavailable\\nTraceback: diagnostic\\n')\n"
                "os.write(1,b'{\\n  \\\"status\\\": \\\"idle\\\",\\n  \\\"text\\\": \\\"\\xc3\\xa4\\\"\\n}\\n\\n')\n")
            release.git(repo,'add','.');release.git(repo,'commit','-qm','fixture')
            cfg=base/'cfg.json';cfg.write_text(json.dumps({'state_dir':str(base/'state'),'output_dir':str(base/'out')}))
            policy=base/'policy';policy.write_text('{}')
            root=base/'releases'
            target=release.create(repo,'HEAD',root,cfg,policy)
            self.addCleanup(lambda:release.thaw_remove(root))
            release.switch(root,target)
            direct=subprocess.run([release.PYTHON,'-B','-m','news_mvp','live-tick','--config',str(target/'config.json')],
                                  cwd=target,capture_output=True)
            wrapped=subprocess.run([release.PYTHON,'-B',str(Path(run_released.__file__).resolve()),
                                    '--root',str(root),'live-tick'],capture_output=True)
            self.assertEqual(wrapped.returncode,0,wrapped.stderr)
            self.assertEqual(wrapped.stdout,direct.stdout)
            self.assertEqual(wrapped.stderr,direct.stderr)

from ops.replay_release import simulate


class CutoverReview(unittest.TestCase):





    def test_simulation_converges_with_state_changes_during_full_and_delta(self):
        report=simulate([0,5,10],[15,20,25,30,35,40],suite=10,full=20,delta=6)
        self.assertEqual(report['ships'],3)
        self.assertGreater(report['max_attempts'],1)
        self.assertTrue(all(r['suite_runs']==1 for r in report['results']))

class StrictContentGateReview(unittest.TestCase):
    def test_inherited_guide_failures_are_refused_after_green_main_integration(self):
        log=(Path(__file__).parent/'fixtures/release_lane/content-known.log').read_text()
        with tempfile.TemporaryDirectory() as tmp:
            def failed(command, **kwargs):
                kwargs['stdout'].write(log)
                return subprocess.CompletedProcess(command,1)
            with patch.object(ship.subprocess,'run',side_effect=failed):
                with self.assertRaisesRegex(RuntimeError,'test suite failed'):
                    ship.test_candidate(Path(tmp),True,Path(tmp)/'tests.log')



class ArtifactWaitReview(unittest.TestCase):
    def test_dispatched_refresh_waits_until_its_real_artifact_exists(self):
        with tempfile.TemporaryDirectory() as tmp:
            state=Path(tmp)
            with sqlite3.connect(state/'jobs.sqlite') as db:
                db.execute('create table site_refreshes(id,status,remote_commit)')
                db.execute("insert into site_refreshes values('refresh','dispatched','exact-commit')")
            self.assertEqual(rehearse.pending_artifacts(state),['site_refreshes:exact-commit'])
            path=state/'site-refresh-deployments/123/live-deployment.json'
            path.parent.mkdir(parents=True)
            path.write_text('{')
            self.assertEqual(rehearse.pending_artifacts(state),['site_refreshes:exact-commit'])
            path.write_text(json.dumps({'remote_commit':'another-commit'}))
            self.assertEqual(rehearse.pending_artifacts(state),['site_refreshes:exact-commit'])
            path.write_text(json.dumps({'remote_commit':'exact-commit'}))
            self.assertEqual(rehearse.pending_artifacts(state),[])
            with sqlite3.connect(state/'jobs.sqlite') as db:
                self.assertEqual(db.execute('select status from site_refreshes').fetchone()[0],'dispatched')


class UnsentReleaseReview(unittest.TestCase):
    def test_pushed_release_without_a_run_is_waited_for_in_every_unfinished_state(self):
        # 31 Dec 2026: article 38771742 was pushed, its dispatch unconfirmed and due to be repeated.
        with tempfile.TemporaryDirectory() as tmp:
            state=Path(tmp)
            with sqlite3.connect(state/'jobs.sqlite') as db:
                db.execute('create table publications(job_id,status,remote_commit)')
                db.execute("insert into publications values('38771742','prepared','06c7ce4d')")
                db.execute("insert into publications values('next','preparing',NULL)")
            for status,expected in [('prepared',1),('dispatching',1),('dispatched',1),('unknown',1),
                                    ('deployed',0),('failed',0)]:
                with self.subTest(status=status):
                    with sqlite3.connect(state/'jobs.sqlite') as db:
                        db.execute("update publications set status=? where job_id='38771742'",(status,))
                    self.assertEqual(rehearse.pending_artifacts(state),['publications:06c7ce4d']*expected)


class ContentRenderStateReview(unittest.TestCase):
    def test_seed_keeps_page_and_small_renditions_without_large_originals(self):
        import shutil
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);recorded=root/'recorded';target=root/'render'
            (recorded/'mvp-assets/responsive').mkdir(parents=True)
            (recorded/'index.html').write_text('<img src="/mvp-assets/original.jpg">')
            (recorded/'mvp-assets/original.jpg').write_bytes(b'large reviewed original')
            (recorded/'mvp-assets/responsive/small.jpg').write_bytes(b'small reviewed rendition')
            def copy(source,destination):
                destination.parent.mkdir(parents=True,exist_ok=True)
                shutil.copyfile(source,destination)
            rehearse.seed_render(recorded,target,copy)
            self.assertEqual((target/'index.html').read_bytes(),(recorded/'index.html').read_bytes())
            self.assertEqual((target/'mvp-assets/responsive/small.jpg').read_bytes(),b'small reviewed rendition')
            self.assertFalse((target/'mvp-assets/responsive/small.jpg').is_symlink())
            self.assertFalse((target/'mvp-assets/original.jpg').exists())

    def test_content_views_ignore_only_responsive_image_attributes(self):
        from ops.rehearsal_worker import content_html
        old='<main>24.12.<img src="/one.jpg" alt="Same" class="hero"></main>'
        transformed=old.replace(' class=', ' srcset="/small.jpg 160w" sizes="160px" class=')
        self.assertEqual(content_html(old),content_html(transformed))
        for changed in (old.replace('24.12.','25.12.'),old.replace('/one.jpg','/two.jpg'),
                        old.replace('hero','changed'),old.replace('Same','Changed'),
                        old.replace('<main>','<main class="different">')):
            self.assertNotEqual(content_html(old),content_html(changed))


class FirstReleaseHealthReview(unittest.TestCase):
    def test_recent_real_deployment_supplies_baseline_without_old_runner_receipts(self):
        from ops.health import working_sources
        with tempfile.TemporaryDirectory() as tmp:
            state=Path(tmp)
            with sqlite3.connect(state/'jobs.sqlite') as db:
                db.execute('create table jobs(id,packet,created_at)')
                db.execute('create table publications(job_id,status)')
                for i,provider,fixture in ((1,'stat',False),(2,'nasa-modis',False),(3,'fixture',True)):
                    packet=json.dumps({'fixture':fixture,'publication_basis':{'provider':provider}})
                    db.execute("insert into jobs values(?,?,datetime('now'))",(i,packet))
                    db.execute("insert into publications values(?,'deployed')",(i,))
            (state/'source-outages.json').write_text('{"nasa-modis":{"error":"already down"}}')
            baseline=working_sources(state)
            self.assertEqual(baseline,{'stat':True})
            with self.assertRaisesRegex(RuntimeError,'all previously working sources'):
                ship.tick_ok({'exit_code':0,'result':{'status':'idle','source_health':{'stat':False}}},baseline)
            self.assertEqual(ship.tick_ok({'exit_code':0,'result':{'status':'idle',
                'source_health':{'stat':False,'another':True}}},baseline)['decision'],'accept')


class StoredExceptionHealthReview(unittest.TestCase):
    def test_controller_caught_exception_cannot_hide_behind_ready(self):
        from ops.health import stored_code_error
        with tempfile.TemporaryDirectory() as tmp:
            state=Path(tmp)
            with sqlite3.connect(state/'jobs.sqlite') as db:
                db.execute('create table jobs(id,error)')
                db.execute('insert into jobs values(?,?)',('job','TypeError: private provider detail'))
            result={'status':'ready','job_id':'job'}
            diagnostic=stored_code_error(state,result)
            self.assertEqual(diagnostic,'TypeError')
            self.assertNotIn('private',diagnostic)
            with self.assertRaisesRegex(RuntimeError,'stored code/policy failure'):
                ship.tick_ok({'exit_code':0,'result':result,'code_error':diagnostic})
            with sqlite3.connect(state/'jobs.sqlite') as db:
                db.execute("update jobs set error='Image pending: outside provider unavailable'")
            self.assertIsNone(stored_code_error(state,result))


import test_site_refresh as refresh_fixtures


class NativeContentContractReview(unittest.TestCase):
    setUp = refresh_fixtures.SiteRefreshTests.setUp

    def test_public_bundle_refuses_contract_failure_before_returning(self):
        from news_mvp.store import database
        from news_mvp.publish import public_bundle
        with database(self.case.state) as store, \
                patch('news_mvp.publish.cmd',return_value=refresh_fixtures.COMMIT), \
                patch('news_mvp.publish.check',side_effect=ValueError('Synthetic resulting bundle contract refusal')):
            with self.assertRaisesRegex(ValueError,'Synthetic resulting bundle contract refusal'):
                public_bundle(store,self.job,self.case.state,site_refresh=True)


class HeadlineProjectionReview(unittest.TestCase):
    def test_warm_projection_tracks_title_and_matching_rule_changes(self):
        from news_mvp import story_recommendations as recommendations
        draft={'title':'OULU avaa koulun'}
        original=recommendations.terms(draft)
        self.assertIn('oulu',original)
        draft['title']='HELSINKI avaa koulun'
        self.assertIn('helsinki',recommendations.terms(draft))
        self.assertNotIn('oulu',recommendations.terms(draft))
        with patch.object(recommendations,'_STOP',recommendations._STOP|{'helsinki'}):
            self.assertNotIn('helsinki',recommendations.terms(draft))
        self.assertIn('helsinki',recommendations.terms(draft))
        self.assertEqual(original,recommendations.terms({'title':'OULU avaa koulun'}))




if __name__ == '__main__':
    unittest.main()




class HealthBaselineOrderReview(unittest.TestCase):
    def test_old_receipt_cannot_erase_working_source_at_activation(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);(root/'health-baselines').mkdir();(root/'ticks').mkdir()
            (root/'health-baselines/new.json').write_text(json.dumps({'providers':{'one':True}}))
            (root/'ticks/old.json').write_text(json.dumps({'finished':1,'exit_code':0,'result':{'source_health':{'one':False}}}))
            (root/'ticks/new.json').write_text(json.dumps({'started':3,'finished':4,'exit_code':0,
                'source_commit':'new','command':'live-tick','result':{'status':'idle','source_health':{'one':False}}}))
            with self.assertRaisesRegex(RuntimeError,'all previously working sources'):
                ship.watch_tick(root,'new',2,timeout=1)


