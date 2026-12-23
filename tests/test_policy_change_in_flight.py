"""A source-policy change must not strand a release that is already out.

23 Dec 2026: a chart correction batch for three statistics articles was deployed at 01:51
UTC. At 02:00 two public bodies were added to the source policy. From 02:05 every publisher
tick died with 'Missing exact text-only policy' while reconciling the finished release, so
no new article could be published.
"""
import copy
import io
import json
import subprocess
import sys
import unittest
from unittest.mock import patch

from news_mvp import backfill, official
from news_mvp.authorization import proposed_policy_v2
from news_mvp.editorial import ROOT, digest
from news_mvp.publish import public_bundle, publish
from news_mvp.release_contract import PolicyChanged, media, receipt_media
from news_mvp.store import database
import test_archive_batch as archive
import test_release_v2 as release_v2

TODAY = official.policy()


def earlier_policy():
    """The same policy one approved public body earlier (the real 23 Dec change)."""
    value = copy.deepcopy(TODAY)
    next(iter(value['press_wire_public_bodies'].values())).pop()
    return value


class EarlierPolicy:
    def start_earlier(self):
        self.old = patch.object(official, 'policy', side_effect=earlier_policy)
        self.old.start()
        self.active = True
        self.addCleanup(self.adopt_today)

    def adopt_today(self):
        if self.active:
            self.old.stop()
            self.active = False


class DispatchedStory(EarlierPolicy, unittest.TestCase):
    def setUp(self):
        self.start_earlier()
        self.case = release_v2.ReleaseV2('test_text_and_image_full_actual_publish_workflow_canonical_next_tick')
        self.case.setUp()
        self.addCleanup(self.case.doCleanups)

    def change_policy(self):
        self.adopt_today()
        policy = proposed_policy_v2()
        policy.update(enabled=True, approved_by='Hermes', review_ref='isolated-test-approval')
        (self.case.state/'steady-state-policy.json').write_text(json.dumps(policy))

    def test_dispatched_story_is_confirmed_after_the_policy_changed(self):
        c, calls = self.case, []
        job = c.ready()
        self.assertNotEqual(json.loads(job['packet'])['publication_basis']['policy_sha256'], digest(TODAY))
        with database(c.state) as store, patch('news_mvp.publish.cmd', side_effect=c.shell(calls)), \
                patch('news_mvp.publish.api', return_value={'object': {'sha': release_v2.REMOTE}}), \
                patch('news_mvp.publish.make_commit', return_value=release_v2.REMOTE), \
                patch('news_mvp.publish.matching_runs', return_value=[]):
            self.assertEqual(publish(store, job, c.state, c.cfg)['status'], 'dispatched')
        record = c.workflow(json.loads((c.state/'release.json').read_text()))
        self.change_policy()
        with self.assertRaises(PolicyChanged):
            media(json.loads(job['packet']), json.loads(job['draft']))
        deployment = c.state/'deployments/123'
        deployment.mkdir(parents=True)
        (deployment/'live-deployment.json').write_text(json.dumps(record))

        def read(request, **kwargs):
            path = c.state/'live-site'/request.full_url.removeprefix('https://uutistenlukija.fi/')
            return io.BytesIO((path/'index.html' if request.full_url.endswith('/') else path).read_bytes())
        with database(c.state) as store, patch('news_mvp.publish.cmd', side_effect=c.shell(calls)), \
                patch('news_mvp.publish.api', return_value={'object': {'sha': release_v2.REMOTE}}), \
                patch('news_mvp.publish.matching_runs', return_value=[
                    {'databaseId': 123, 'status': 'completed', 'conclusion': 'success'}]), \
                patch('urllib.request.urlopen', side_effect=read):
            self.assertEqual(publish(store, job, c.state, c.cfg)['status'], 'deployed')

    def test_unreleased_story_is_retired_once_instead_of_crashing_every_tick(self):
        c = self.case
        job = c.ready()
        self.change_policy()
        for prepared in (False, True):
            with self.subTest(prepared=prepared), database(c.state) as store, \
                    patch('news_mvp.publish.cmd', side_effect=c.shell([])):
                if prepared:
                    store.db.execute("INSERT INTO publications(job_id,packet_sha,draft_sha,source_commit,status) "
                                     "VALUES(?,?,?,?,'preparing')", (job['id'], 'a'*64, 'b'*64, 'c'*40))
                    store.db.commit()
                self.assertEqual(publish(store, job, c.state, c.cfg),
                                 {'status': 'policy_changed_before_publication', 'job_id': job['id']})
                row = store.get(job['id'])
                self.assertEqual(row['status'], 'failed')
                self.assertIn('Source policy changed', row['error'])
                self.assertEqual([tuple(r) for r in store.db.execute('SELECT status FROM publications')],
                                 [('failed',)] if prepared else [])

    def test_new_story_receipt_still_needs_the_current_policy(self):
        c = self.case
        job = c.ready()
        with database(c.state) as store, patch('news_mvp.publish.cmd', side_effect=c.shell([])):
            _, receipt = public_bundle(store, job, c.state)
        receipt_media(receipt)
        self.change_policy()
        with self.assertRaises(PolicyChanged):
            receipt_media(receipt)
        # A batch that does not contain exactly this article opens nothing.
        record = {k: receipt[k] for k in ('job_id', 'packet_sha256', 'draft_sha256')}
        for records, sha in (([dict(record, job_id='f'*64)], None), ([dict(record, draft_sha256='f'*64)], None),
                             ([record], 'f'*64), ([], None)):
            forged = dict(receipt, image_backfill=records, image_backfill_sha256=sha or digest(records))
            with self.assertRaises(PolicyChanged):
                receipt_media(forged)


class ArchiveCorrection(EarlierPolicy, unittest.TestCase):
    def test_correction_of_older_articles_ships_under_the_new_policy(self):
        self.start_earlier()
        batch = archive.ArchiveBatch('test_one_anchor_exact_release_history_and_live_readback')
        batch.setUp()
        self.addCleanup(batch.doCleanups)
        self.adopt_today()
        state = batch.c.state
        with database(state) as store, patch('news_mvp.publish.cmd', return_value='c'*40):
            anchor = batch.install(store)
            records = backfill.release_records(store, anchor)
            root, receipt = public_bundle(store, store.get(anchor), state)
        released = records[0]['packet']['publication_basis']['policy_sha256']
        self.assertNotEqual(released, digest(TODAY))
        self.assertEqual(receipt['text_only']['policy_sha256'], released)
        self.assertEqual({r['text_only']['policy_sha256'] for r in records}, {released})
        path = batch.c.root/'release.json'
        path.write_text(json.dumps(receipt))
        result = subprocess.run([sys.executable, '-B', str(ROOT/'cutover/check_release.py'), str(root), str(path)],
                                capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == '__main__':
    unittest.main()
