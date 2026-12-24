import contextlib
import io
import unittest
from unittest.mock import patch

import news_mvp.publish as p
from news_mvp.publish import ensure_site_refresh_table, ensure_table
from news_mvp.store import database
import test_site_refresh as base
import test_tick_budget as article

# Exact refusal GitHub gave site refresh 57a79351 three times on 24 Dec 2026 (16:06, 16:21, 16:36
# UTC) for a commit its REST API served completely.
REFUSED = 'GitHub PATCH git/refs/heads/main: HTTP 422 ValueError: {"message": "Object does not exist"}'
LOST = '7608074721f7f7d510ff473551853562ecc75ee7'
REBUILT = 'c'*40


class GitHub:
    """Serves every read; the git storage accepts only `stored` commits as main."""

    def __init__(self, stored=(REBUILT,), refusals=None, error=REFUSED):
        self.main, self.stored, self.error = 'b'*40, set(stored), error
        self.refusals, self.patches, self.made = refusals, [], []

    def api(self, path, data=None, method=None):
        if path == 'git/ref/heads/main':
            return {'object': {'sha': self.main}}
        if path == 'git/refs/heads/main' and method == 'PATCH':
            assert data['force'] is False
            self.patches.append(data['sha'])
            if self.refusals:
                self.refusals -= 1
            elif self.refusals == 0 or data['sha'] in self.stored:
                self.main = data['sha']
                return {'object': {'sha': self.main}}
            raise RuntimeError(self.error)
        raise AssertionError(('unfaked api', path, method))

    def make_commit(self, site, receipt, distrust_checkpoints=False):
        self.made.append(distrust_checkpoints)
        return LOST if len(self.made) == 1 else REBUILT


class FastForward(unittest.TestCase):
    def move(self, github, commit=LOST):
        said = io.StringIO()
        with patch('news_mvp.publish.api', side_effect=github.api), \
                patch('news_mvp.publish.time.sleep') as sleep, contextlib.redirect_stderr(said):
            try:
                p.fast_forward_main(commit)
            finally:
                self.waits = [call.args[0] for call in sleep.call_args_list]
        return said.getvalue()

    def test_short_storage_lag_is_waited_out_and_recorded(self):
        said = self.move(GitHub(refusals=2))
        self.assertEqual(self.waits, [5, 10])
        self.assertIn('Upload retry recovered: git/refs after HTTP 422 object lag', said)

    def test_lasting_refusal_is_raised_after_about_a_minute(self):
        with self.assertRaisesRegex(RuntimeError, 'Object does not exist'):
            self.move(GitHub())
        self.assertEqual(self.waits, list(p.STORAGE_LAG_WAITS))
        self.assertLessEqual(sum(self.waits), 90)

    def test_conflict_and_outage_are_not_asked_again(self):
        for text in ('GitHub PATCH git/refs/heads/main: HTTP 422 {"message": "Update is not a fast forward"}',
                     'GitHub PATCH git/refs/heads/main: HTTP 500 '):
            with self.assertRaises(RuntimeError):
                self.move(GitHub(error=text))
            self.assertEqual(self.waits, [])

    def test_tick_budget_ends_the_waiting(self):
        self.addCleanup(p.set_deadline, None)
        p.set_deadline(0)
        with self.assertRaises(RuntimeError):
            self.move(GitHub())
        self.assertEqual(self.waits, [])


class SiteRefreshRebuild(unittest.TestCase):
    setUp = base.SiteRefreshTests.setUp
    shell = base.SiteRefreshTests.shell

    def tick(self, github):
        with patch('news_mvp.publish.guard'), patch('news_mvp.publish.cmd', side_effect=self.shell([])), \
                patch('news_mvp.publish.api', side_effect=github.api), \
                patch('news_mvp.publish.commit_objects_missing', return_value=False), \
                patch('news_mvp.publish.make_commit', side_effect=github.make_commit), \
                patch('news_mvp.publish.matching_runs', return_value=[]), \
                patch('news_mvp.publish.time.sleep'), contextlib.redirect_stderr(io.StringIO()):
            return p.site_refresh(self.case.config, self.case.cfg)

    def row(self):
        with database(self.case.state) as store:
            return dict(store.db.execute('SELECT * FROM site_refreshes').fetchone())

    def test_real_case_is_rebuilt_and_dispatched_in_the_same_tick(self):
        github = GitHub()
        result = self.tick(github)
        self.assertEqual((result['status'], result['remote_commit']), ('dispatched', REBUILT))
        self.assertEqual(github.main, REBUILT)
        self.assertEqual(github.made, [False, True])  # the rebuild trusts no old upload
        self.assertEqual((self.row()['status'], self.row()['remote_commit']), ('dispatched', REBUILT))

    def test_storage_that_loses_everything_gets_one_rebuild_per_tick_and_a_limit(self):
        github = GitHub(stored=())
        self.assertEqual(self.tick(github)['status'], 'preparation_continues')
        self.assertEqual(len(github.made), 2)
        for _ in range(12):
            if self.row()['status'] == 'unknown':
                break
            with contextlib.suppress(RuntimeError):
                self.tick(github)
        self.assertEqual(self.row()['status'], 'unknown')
        self.assertLessEqual(len(github.made), p.ORPHAN_REBUILD_LIMIT+1)


class ArticleRebuild(unittest.TestCase):
    setUp = article.TickBudget.setUp
    _row = article.TickBudget._row

    def tick(self, store, github, make=None):
        with patch('news_mvp.publish.guard'), patch('news_mvp.publish.cmd', return_value='source'), \
                patch('news_mvp.publish.public_bundle', return_value=(None, {})), \
                patch('news_mvp.publish.api', side_effect=github.api), \
                patch('news_mvp.publish.commit_objects_missing', return_value=False), \
                patch('news_mvp.publish.make_commit', side_effect=make or github.make_commit), \
                patch('news_mvp.publish.matching_runs', return_value=[]), \
                patch('news_mvp.publish.dispatch_deploy'), \
                patch('news_mvp.publish.time.sleep'), contextlib.redirect_stderr(io.StringIO()):
            return p.publish(store, self.job, self.config['state_dir'], self.config_path)

    def test_article_is_rebuilt_in_the_same_tick_without_losing_an_attempt(self):
        with database(self.config['state_dir']) as store:
            self._row(store)
            github = GitHub()
            result = self.tick(store, github)
            self.assertEqual((result['status'], result['remote_commit']), ('dispatched', REBUILT))
            self.assertEqual(github.made, [False, True])
            self.assertEqual(store.db.execute('SELECT attempts FROM publications').fetchone()[0], 1)

    def test_rebuild_count_survives_a_budget_stop_and_an_outage(self):
        for error, prefix in ((p.PreparationDeferred('budget'), 'Deferred: '),
                              (p.UncommittedPreparationError('GitHub POST git/blobs: HTTP 500 '), 'Transient 1: ')):
            with self.subTest(prefix), database(self.config['state_dir']) as store:
                if prefix.startswith('Deferred'):
                    self._row(store)
                store.db.execute("UPDATE publications SET error='OrphanCommit 2: GitHub cannot fast-forward'")
                store.db.commit()
                self.tick(store, GitHub(), make=error)
                saved = store.db.execute('SELECT error FROM publications').fetchone()[0]
                self.assertTrue(saved.startswith(prefix+'OrphanCommit 2: '), saved)
                self.assertEqual(p.orphan_rebuild_count(saved), 3)


if __name__ == '__main__':
    unittest.main()
