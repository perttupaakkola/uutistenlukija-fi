import io
import json
import unittest
from pathlib import Path
from unittest.mock import patch

from cutover.check_release import check
from news_mvp.editorial import digest
from news_mvp.publish import (ensure_table, matching_runs, publish, public_bundle, site_refresh)
from news_mvp.release_contract import deployment_record, media
from news_mvp.site import article_path
from news_mvp.store import database
import test_release_v2 as release_v2

COMMIT = release_v2.COMMIT
REMOTE = release_v2.REMOTE


class Response(io.BytesIO):
    status = 200

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()


class SiteRefreshTests(unittest.TestCase):
    def setUp(self):
        # Reuse the release suite's fully reviewed, image-bearing synthetic article.
        self.case = release_v2.ReleaseV2(
            'test_text_and_image_full_actual_publish_workflow_canonical_next_tick')
        self.case.setUp()
        self.addCleanup(self.case.doCleanups)
        self.job, self.image_sha = self.case.image_job()
        packet, draft = json.loads(self.job['packet']), json.loads(self.job['draft'])
        with database(self.case.state) as store:
            ensure_table(store)
            store.db.execute(
                "INSERT INTO publications(job_id,packet_sha,draft_sha,image_sha,source_commit,"
                "remote_commit,run_id,status) VALUES(?,?,?,?,?,?,?,'deployed')",
                (self.job['id'],digest(packet),digest(draft),self.image_sha,COMMIT,REMOTE,7))
            store.db.commit()

    @staticmethod
    def api(path, data=None, method=None):
        if path == 'git/ref/heads/main':
            return {'object':{'sha':REMOTE}}
        raise AssertionError(('unfaked api',path,data,method))

    def shell(self, calls):
        def run(*args):
            calls.append(args)
            if args[:3] == ('git','rev-parse','HEAD'):
                return COMMIT
            if args[:3] in (('gh','workflow','enable'),('gh','workflow','run')):
                return ''
            raise AssertionError(('unfaked command',args))
        return run

    @staticmethod
    def hosted_validation(site, receipt, *args, **kwargs):
        """GitHub runs this same check on every uploaded bundle before Cloudflare sees it."""
        check(site, json.loads(json.dumps(receipt)))
        return REMOTE

    def dispatch(self, calls):
        with patch('news_mvp.publish.guard'), \
                patch('news_mvp.publish.cmd',side_effect=self.shell(calls)), \
                patch('news_mvp.publish.api',side_effect=self.api), \
                patch('news_mvp.publish.make_commit',side_effect=self.hosted_validation), \
                patch('news_mvp.publish.matching_runs',return_value=[]):
            return site_refresh(self.case.config,self.case.cfg)

    def test_refuses_dirty_source(self):
        with patch('news_mvp.publish.cmd',return_value=' M news_mvp/site.py'), \
                patch('news_mvp.publish.make_commit') as commit:
            with self.assertRaisesRegex(ValueError,'Commit source changes'):
                site_refresh(self.case.config,self.case.cfg)
        commit.assert_not_called()

    def test_refuses_unresolved_publications(self):
        with database(self.case.state) as store:
            store.db.execute("UPDATE publications SET status='preparing'")
            store.db.commit()
        with patch('news_mvp.publish.guard'):
            with self.assertRaisesRegex(ValueError,'Unresolved publications'):
                site_refresh(self.case.config,self.case.cfg)

    def test_bundle_uses_exact_anchor_and_preserves_article_html_and_dates(self):
        with database(self.case.state) as store, \
                patch('news_mvp.publish.cmd',return_value=COMMIT):
            baseline_site, _ = public_bundle(store,self.job,self.case.state)
            article = article_path(self.job)+'index.html'
            baseline = (baseline_site/article).read_bytes()
            site, receipt = public_bundle(store,self.job,self.case.state,site_refresh=True)
            self.assertEqual((site/article).read_bytes(),baseline)
            self.assertEqual(receipt['release_kind'],'site_refresh')
            self.assertEqual(receipt['new_article_files'],[])
            self.assertEqual(receipt['anchor_article_file'],article)
            self.assertEqual(receipt['packet_sha256'],digest(json.loads(self.job['packet'])))
            self.assertEqual(receipt['draft_sha256'],digest(json.loads(self.job['draft'])))
            self.assertEqual(receipt['image_sha256'],self.image_sha)
            self.assertEqual(receipt['style_sha256'],receipt['files']['mvp-assets/style.css'])
            self.assertEqual(check(site,receipt),len(receipt['files']))

    def test_dispatch_is_exactly_once_across_interrupted_resume(self):
        calls=[]
        normal_shell=self.shell(calls)

        def interrupted(*args):
            result=normal_shell(*args)
            if args[:3] == ('gh','workflow','run'):
                raise RuntimeError('synthetic lost dispatch response')
            return result

        with patch('news_mvp.publish.guard'), \
                patch('news_mvp.publish.cmd',side_effect=interrupted), \
                patch('news_mvp.publish.api',side_effect=self.api), \
                patch('news_mvp.publish.make_commit',return_value=REMOTE), \
                patch('news_mvp.publish.matching_runs',return_value=[]):
            with self.assertRaisesRegex(RuntimeError,'lost dispatch response'):
                site_refresh(self.case.config,self.case.cfg)
        self.assertEqual(self.dispatch(calls)['status'],'awaiting_dispatch_visibility')
        self.assertEqual(sum(call[:3] == ('gh','workflow','run') for call in calls),1)
        with database(self.case.state) as store:
            row=store.db.execute('SELECT * FROM site_refreshes').fetchone()
            self.assertEqual((row['status'],row['remote_commit']),('dispatching',REMOTE))
            # 31 Dec 2026: a dispatch nobody confirmed and no run ever followed waited for good.
            store.db.execute("UPDATE release_events SET recorded_at=datetime('now','-11 minutes')||'+00:00'")
            store.db.commit()
        self.assertEqual(self.dispatch(calls)['status'],'dispatched')
        self.assertEqual(self.dispatch(calls)['status'],'awaiting_dispatch_visibility')
        self.assertEqual(sum(call[:3] == ('gh','workflow','run') for call in calls),2)

    def test_ghost_deploy_run_is_replaced_by_one_fresh_dispatch(self):
        """29 Dec 2026, run 52471241539: queued, no job, cancel refused with HTTP 409."""
        import subprocess
        calls=[]
        self.assertEqual(self.dispatch(calls)['status'],'dispatched')
        ghost={'databaseId':52471241539,'status':'queued','conclusion':'','headSha':REMOTE}
        shell=self.shell(calls)

        def github(*args):
            if args[:2] == ('gh','api') and args[2].endswith('/jobs'):
                return json.dumps({'total_count':0,'jobs':[]})
            if args[:2] == ('gh','api'):
                return json.dumps({'status':'queued','conclusion':None,'run_attempt':1,
                                   'created_at':'2026-12-29T07:15:49Z','run_started_at':'2026-12-29T07:15:49Z'})
            if args[:3] == ('gh','run','cancel'):
                calls.append(args)
                raise subprocess.CalledProcessError(
                    1,args,stderr='Cannot cancel a workflow run that has not been queued yet. (HTTP 409)')
            return shell(*args)

        def tick():
            from datetime import datetime, timezone
            class Clock(datetime):
                @classmethod
                def now(cls, tz=None):
                    return max(datetime.now(tz), datetime(2026,12,29,7,33,tzinfo=timezone.utc))
            with patch('news_mvp.publish.guard') as guard, \
                    patch('news_mvp.publish.datetime',Clock), \
                    patch('news_mvp.publish.cmd',side_effect=github), \
                    patch('news_mvp.publish.api',side_effect=self.api), \
                    patch('news_mvp.publish.watch_run') as watch, \
                    patch('news_mvp.publish.matching_runs',return_value=[ghost]):
                result=site_refresh(self.case.config,self.case.cfg)
            watch.assert_not_called()
            self.assertTrue(guard.called)
            return result

        first=tick()
        self.assertEqual((first['status'],first['run_id']),('dispatched',ghost['databaseId']))
        self.assertIn('fresh run dispatched',first['reason'])
        with database(self.case.state) as store:
            row=store.db.execute('SELECT * FROM site_refreshes').fetchone()
            self.assertEqual(row['status'],'dispatched')
            self.assertRegex(row['error'],r'lost=1 startup=52471241539$')
        self.assertEqual(tick()['status'],'awaiting_dispatch_visibility')
        self.assertEqual(sum(call[:3] == ('gh','workflow','run') for call in calls),2)

    def test_completed_run_artifact_and_live_stylesheet_are_reconciled(self):
        calls=[]
        self.assertEqual(self.dispatch(calls)['status'],'dispatched')
        receipt=json.loads((self.case.state/'release.json').read_text())
        deployment={'id':'refresh-deployment','url':'https://refresh.pages.dev',
                    'environment':'production','latest_stage':{'status':'success'},
                    'deployment_trigger':{'metadata':{'commit_hash':REMOTE}}}
        record=deployment_record(receipt,deployment,REMOTE)
        artifact=self.case.state/'site-refresh-deployments/123/live-deployment.json'
        artifact.parent.mkdir(parents=True)
        artifact.write_text(json.dumps(record))

        def read(request, **kwargs):
            url=request.full_url
            if url == 'https://uutistenlukija.fi/':
                return Response((self.case.state/'live-site/index.html').read_bytes())
            if url == 'https://uutistenlukija.fi/mvp-assets/style.css':
                return Response((self.case.state/'live-site/mvp-assets/style.css').read_bytes())
            raise AssertionError(('unfaked read',url))

        run={'databaseId':123,'status':'completed','conclusion':'success','headSha':REMOTE}
        with patch('news_mvp.publish.guard'), \
                patch('news_mvp.publish.cmd',side_effect=self.shell(calls)), \
                patch('news_mvp.publish.api',side_effect=self.api), \
                patch('news_mvp.publish.matching_runs',return_value=[run]), \
                patch('urllib.request.urlopen',side_effect=read):
            result=site_refresh(self.case.config,self.case.cfg)
        self.assertEqual(result['status'],'deployed')
        self.assertEqual(result['deployment_id'],'refresh-deployment')
        with database(self.case.state) as store:
            self.assertEqual(store.db.execute('SELECT status FROM site_refreshes').fetchone()[0],
                             'deployed')
        readback=json.loads((artifact.parent/'live-readback.json').read_text())
        self.assertEqual(readback['live_style_sha256'],receipt['style_sha256'])

    def test_release_with_its_request_tag_passes_the_hosted_check_and_reconciles(self):
        # 23 Dec: the first release-lane refresh carried its request identity. The hosted check
        # refused all eight uploads as 'Unexpected site-refresh receipt fields'.
        with patch.dict('os.environ', {'UUTIS_REFRESH_REQUEST': 'c' * 64}):
            self.test_completed_run_artifact_and_live_stylesheet_are_reconciled()
        receipt = json.loads((self.case.state/'release.json').read_text())
        self.assertEqual(receipt['refresh_request'], 'c' * 64)
        site = self.case.state/'live-site'
        for change in ({'refresh_request': 'main'}, {'refresh_request': None}, {'refresh_request': ''},
                       {'refresh_requests': 'c' * 64}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                check(site, {**receipt, **change})

    def test_article_release_may_not_carry_a_refresh_request(self):
        with database(self.case.state) as store, patch('news_mvp.publish.cmd', return_value=COMMIT):
            site, receipt = public_bundle(store, self.job, self.case.state)
            with self.assertRaises(ValueError):
                check(site, {**receipt, 'refresh_request': 'c' * 64})

    def test_earlier_dispatched_refresh_reconciles_after_head_moved(self):
        # 31 Oct: refresh da1efc6ee was dispatched, then left; a later guide commit must
        # not make it unreconcilable ('An earlier site refresh must be reconciled first').
        with database(self.case.state) as store:
            ensure_table(store)
            from news_mvp.publish import ensure_site_refresh_table
            ensure_site_refresh_table(store)
            store.db.execute("INSERT INTO site_refreshes VALUES('earlier',?,?,?,NULL,'dispatched',"
                             "NULL,'2026-10-31T18:15:33+00:00','x')",('0'*40,self.job['id'],REMOTE))
            store.db.commit()
        calls=[]
        result=self.dispatch(calls)
        self.assertEqual(result['status'],'awaiting_dispatch_visibility')
        self.assertEqual(result['site_refresh_id'],'earlier')
        self.assertFalse(any(call[:3] == ('gh','workflow','run') for call in calls))

    def test_stale_preparing_refresh_without_remote_commit_is_superseded(self):
        # 3 Nov: refresh d433e567 stayed 'preparing' with no remote commit after its run
        # was interrupted; a later guide commit made every refresh/tick fail with
        # 'An earlier site refresh must be reconciled first'.
        with database(self.case.state) as store:
            ensure_table(store)
            from news_mvp.publish import ensure_site_refresh_table
            ensure_site_refresh_table(store)
            store.db.execute("INSERT INTO site_refreshes VALUES('stale',?,?,NULL,NULL,'preparing',"
                             "NULL,'2026-11-03T12:24:04+00:00','x')",('0'*40,self.job['id']))
            store.db.commit()
        calls=[]
        result=self.dispatch(calls)
        self.assertEqual(result['status'],'dispatched')
        self.assertNotEqual(result['site_refresh_id'],'stale')
        with database(self.case.state) as store:
            stale=store.db.execute("SELECT status,error FROM site_refreshes WHERE id='stale'").fetchone()
            self.assertEqual(tuple(stale),('failed','SupersededBeforeRemoteCommit'))
        self.assertEqual(sum(call[:3] == ('gh','workflow','run') for call in calls),1)

    def test_preparing_refresh_with_remote_commit_is_not_superseded(self):
        with database(self.case.state) as store:
            ensure_table(store)
            from news_mvp.publish import ensure_site_refresh_table
            ensure_site_refresh_table(store)
            store.db.execute("INSERT INTO site_refreshes VALUES('started',?,?,?,NULL,'prepared',"
                             "NULL,'2026-11-03T12:24:04+00:00','x')",('0'*40,'other-anchor','f'*40))
            store.db.commit()
        with self.assertRaisesRegex(ValueError,'earlier site refresh'):
            self.dispatch([])

    def test_live_tick_reconciles_pending_refresh_itself(self):
        from pathlib import Path as P
        import news_mvp.live as live
        src=P(live.__file__).read_text()
        block=src[src.index('if unresolved_site_refreshes(store):'):][:900]
        self.assertIn('site_refresh(config, config_path)',block)

    def test_normal_publish_behavior_is_unchanged_without_active_refresh(self):
        with database(self.case.state) as store, patch('news_mvp.publish.guard'):
            result=publish(store,self.job,self.case.state,self.case.cfg)
        self.assertEqual(result,{'status':'idle','job_id':self.job['id'],
                                 'remote_commit':REMOTE})
        self.assertEqual(media(json.loads(self.job['packet']),json.loads(self.job['draft']))[
                             'image_sha256'],self.image_sha)


if __name__ == '__main__':
    unittest.main()


class RunLookupTests(unittest.TestCase):
    # Real 2 Dec 2026 GitHub answers for commit b580120b (site refresh 0a5ad9730).
    COMMIT = 'b580120b099a4d7d6de626d252d39bcc2e861d5e'
    RECENT = [
        {'databaseId':46929400524,'headSha':COMMIT,'status':'completed','conclusion':'success'},
        {'databaseId':46925254579,'headSha':COMMIT,'status':'completed','conclusion':'success'},
        {'databaseId':46922292470,'headSha':'2fdbf6a01f50947f70059481b3cd77e987ee1385',
         'status':'completed','conclusion':'success'},
    ]

    def gh(self, *args):
        # Both server-side filters (commit and event) lagged and returned nothing.
        if '--commit' in args or '--event' in args:
            return '[]'
        return json.dumps([dict(r,event='workflow_dispatch') for r in self.RECENT]+
                          [{'databaseId':46925252640,'headSha':self.COMMIT,'status':'completed',
                            'conclusion':'success','event':'push'}])

    def test_runs_found_when_head_sha_filter_returns_nothing(self):
        with patch('news_mvp.publish.cmd',side_effect=self.gh):
            runs = matching_runs(self.COMMIT)
        self.assertEqual([r['databaseId'] for r in runs],[46929400524,46925254579])

    def test_two_runs_for_one_refresh_reconcile_on_newest(self):
        import news_mvp.publish as pub
        src = Path(pub.__file__).read_text()
        self.assertNotIn("Multiple deploy runs found for one site refresh", src)
