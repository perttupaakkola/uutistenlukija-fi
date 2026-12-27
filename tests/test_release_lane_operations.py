"""Operator review, 23 Dec 2026: faults that would only show after the switch. Disposable repositories only."""
import json
from pathlib import Path
import subprocess
import sys
import time
import unittest
from unittest.mock import patch

from ops import rehearse, release, ship, source_edit
from ops.browser_check import BrowserFailure
import test_release_lane_ship as base


class AfterTheSwitch(unittest.TestCase):
    setUp = base.Shipping.setUp
    suite_gate = base.Shipping.suite_gate
    refresh = base.Shipping.refresh
    run_ship = base.Shipping.run_ship

    def rehearsal(self, tree, commit, config, **kwargs):
        result = base.Shipping.rehearsal(self, tree, commit, config, **kwargs)
        return dict(result, policy_sha256=release.sha(kwargs['policy']))

    def commit(self, name, text, message):
        (self.repo / name).parent.mkdir(exist_ok=True)
        (self.repo / name).write_text(text)
        release.git(self.repo, 'add', '-A')
        release.git(self.repo, 'commit', '-qm', message)
        return release.git(self.repo, 'rev-parse', 'HEAD')

    def test_reviewed_policy_becomes_the_approved_one_after_a_good_release(self):
        # Otherwise every later release compares with the old policy, finds no reviews/ record
        # in its own change and is refused: one source change would end all releases.
        new = self.base / 'new-policy.json'
        new.write_text('{"source_policy_sha256": "new"}')
        def derived(tree, before, commit, config, approved, output):
            return new
        with patch.object(ship.ship_policy, 'candidate_policy', derived), \
                patch.object(ship.ship_policy, 'wait_old_policy'):
            self.assertEqual(self.run_ship()['phase'], 'complete')
        self.assertEqual(self.policy.read_text(), new.read_text())
        self.assertEqual(len(list((self.root / 'policy-history').glob('*.json'))), 1)

    def test_failed_release_leaves_the_approved_policy_alone(self):
        new = self.base / 'new-policy.json'
        new.write_text('{"source_policy_sha256": "new"}')
        def broken(*a):
            raise RuntimeError('tick failed')
        with patch.object(ship.ship_policy, 'candidate_policy', lambda *a: new), \
                patch.object(ship.ship_policy, 'wait_old_policy'), self.assertRaises(RuntimeError):
            self.run_ship(observe=broken)
        self.assertEqual(self.policy.read_text(), '{}')

    def test_edit_that_fails_its_tests_is_taken_out_of_main(self):
        before = release.git(self.repo, 'rev-parse', 'main')
        bad = self.commit('code.py', 'broken', 'bad edit')
        outcome = ship.ship_source.withdraw(self.repo, self.root, 'main', before, bad)
        self.assertEqual(release.git(self.repo, 'rev-parse', 'main'), before)
        self.assertEqual((self.repo / 'code.py').read_text(), 'v=1\n')
        # Never lost: the commit stays reachable for repair.
        self.assertEqual(release.git(self.repo, 'rev-parse', 'refs/release-lane/withdrawn/' + bad), bad)
        self.assertEqual(outcome, before)

    def test_withdrawing_keeps_work_committed_after_the_bad_edit(self):
        before = release.git(self.repo, 'rev-parse', 'main')
        bad = self.commit('code.py', 'broken', 'bad edit')
        self.commit('data/other.json', '{}', 'somebody else')
        ship.ship_source.withdraw(self.repo, self.root, 'main', before, bad)
        self.assertEqual((self.repo / 'code.py').read_text(), 'v=1\n')
        self.assertEqual((self.repo / 'data/other.json').read_text(), '{}')
        ship.ship_source.check_refusals(self.repo, self.root, 'main')

    def test_failed_edit_command_leaves_a_clean_folder_and_a_saved_patch(self):
        command = [sys.executable, '-c', "open('code.py','w').write('half');open('new.txt','w').write('x');raise SystemExit(3)"]
        with self.assertRaises(RuntimeError):
            source_edit.edit(self.repo, command, root=self.root)
        self.assertEqual(release.git(self.repo, 'status', '--porcelain'), '')
        self.assertEqual((self.repo / 'code.py').read_text(), 'v=1\n')
        saved = list((self.root / 'failed-edits').glob('*.patch'))
        self.assertEqual(len(saved), 1)
        self.assertIn('new.txt', saved[0].read_text())

    def test_a_cherry_pick_that_stopped_halfway_does_not_block_the_next_edit(self):
        base_commit = release.git(self.repo, 'rev-parse', 'HEAD').strip()
        main = release.git(self.repo, 'rev-parse', '--abbrev-ref', 'HEAD').strip()
        release.git(self.repo, 'checkout', '-qb', 'work')
        self.commit('code.py', 'v=2\n', 'one')
        self.commit('code.py', 'v=3\n', 'two')
        release.git(self.repo, 'checkout', '-qb', 'later', base_commit)
        self.commit('later.txt', 'x', 'later')
        release.git(self.repo, 'checkout', '-q', main)
        self.commit('code.py', 'v=9\n', 'conflicts with work')
        with self.assertRaises(RuntimeError):
            source_edit.edit(self.repo, ['git', 'cherry-pick', base_commit + '..work'], root=self.root)
        source_edit.edit(self.repo, ['git', 'cherry-pick', base_commit + '..later'], root=self.root)
        source_edit.edit(self.repo, ['git', 'commit', '--allow-empty', '-qm', 'and another'], root=self.root)
        self.assertEqual((self.repo / 'later.txt').read_text(), 'x')

    def test_slow_refresh_is_resumed_and_leaves_no_second_publisher(self):
        pid = self.base / 'pid'
        script = self.base / 'slow.py'
        script.write_text("import subprocess,sys,time\np=subprocess.Popen([sys.executable,'-c','import time;time.sleep(60)'])\n"
                          f"open({str(pid)!r},'w').write(str(p.pid))\ntime.sleep(60)\n")
        with self.assertRaises(subprocess.TimeoutExpired):
            ship.run_group([sys.executable, str(script)], timeout=2)
        time.sleep(.3)
        stat = Path('/proc') / pid.read_text() / 'stat'
        self.assertTrue(not stat.exists() or stat.read_text().split()[2] == 'Z')

    def test_brief_live_page_failure_is_checked_again_before_undoing(self):
        calls = []
        def flaky(*a):
            calls.append(1)
            if len(calls) < 3:
                raise BrowserFailure('broken images: one slow picture')
            return {'ok': True}
        self.assertTrue(ship.settled_pages(flaky, 'https://example.invalid', ['/'], pause=0)['ok'])
        self.assertEqual(len(calls), 3)
        with self.assertRaises(BrowserFailure):
            ship.settled_pages(lambda *a: (_ for _ in ()).throw(BrowserFailure('really broken')), 'x', ['/'], pause=0)



class OutsideHiccups(unittest.TestCase):
    """23 Dec: the last old-style ship met 'Live current facts differ from release' and simply asked again."""

    def setUp(self):
        import tempfile
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        (self.root / 'state').mkdir()
        target = self.root / 'releases' / 'r'
        target.mkdir(parents=True)
        (target / 'config.json').write_text(json.dumps({'state_dir': str(self.root / 'state')}))
        (self.root / 'current').symlink_to(target)
        import sqlite3
        with sqlite3.connect(self.root / 'state' / 'jobs.sqlite') as db:
            db.execute('CREATE TABLE site_refreshes(id,source_commit,status)')
            db.execute('CREATE TABLE site_refresh_requests(refresh_id,request)')

    def refresh(self, answers, request='a' * 64, **kwargs):
        """answers: (exit code, stdout dict or stderr text); a deployed answer records the asked request."""
        import sqlite3
        asked, answers = [], list(answers)

        def run(command, timeout):
            asked.append(command[command.index('--refresh-request') + 1])
            code, value = answers.pop(0) if len(answers) > 1 else answers[0]
            if code:
                return subprocess.CompletedProcess(command, code, '', value)
            if value['status'] == 'deployed':
                with sqlite3.connect(self.root / 'state' / 'jobs.sqlite') as db:
                    db.execute("INSERT INTO site_refreshes VALUES('id','c','deployed')")
                    db.execute("INSERT INTO site_refresh_requests VALUES('id',?)", (asked[-1],))
                value = dict(value, site_refresh_id='id')
            return subprocess.CompletedProcess(command, 0, json.dumps(value), '')
        with patch.object(ship, 'run_group', run), patch.object(ship.time, 'sleep'):
            return ship.refresh(self.root, 'c', request=request, **kwargs), asked

    def test_passing_errors_are_asked_again(self):
        for message in ('ValueError: Live current facts differ from release',
                        'ValueError: Unresolved publications must be reconciled before site refresh',
                        'urllib.error.URLError: <urlopen error timed out>'):
            with self.subTest(message=message):
                self.setUp()
                result, asked = self.refresh([(1, message), (1, message), (0, {'status': 'deployed'})])
                self.assertEqual((result['status'], len(asked)), ('deployed', 3))

    def test_reason_is_kept_when_the_retry_succeeds(self):
        # 23 Dec: a refresh failed once, the retry worked, and nobody could tell what had gone wrong.
        self.refresh([(1, 'Traceback\nValueError: HTTP 401 token ' + 'k3Y_' * 12), (0, {'status': 'deployed'})])
        kept = (self.root / 'refresh-errors.log').read_text()
        self.assertIn('ValueError: HTTP 401 token [long value]', kept)
        self.assertNotIn('k3Y_', kept)

    def test_our_own_bug_is_refused_at_once(self):
        with self.assertRaisesRegex(RuntimeError, 'KeyError'):
            self.refresh([(1, "Traceback\nKeyError: 'x'"), (0, {'status': 'deployed'})])

    def test_error_that_stays_is_refused_with_its_text(self):
        with self.assertRaisesRegex(RuntimeError, 'Live current facts differ'):
            self.refresh([(1, 'ValueError: Live current facts differ from release')], patience=0)

    def test_waiting_for_a_story_does_not_use_up_the_patience(self):
        waiting = (1, 'ValueError: Unresolved publications must be reconciled before site refresh')
        result, _ = self.refresh([waiting, waiting, (0, {'status': 'deployed'})], patience=0)
        self.assertEqual(result['status'], 'deployed')

    def test_github_or_replaced_preparation_gets_a_fresh_request(self):
        for error in ('UncommittedPreparationError: RuntimeError: GitHub POST git/trees: HTTP 500',
                      'SupersededBeforeRemoteCommit'):
            with self.subTest(error=error):
                self.setUp()
                result, asked = self.refresh([(0, {'status': 'failed', 'error': error}), (0, {'status': 'deployed'})])
                self.assertEqual(result['status'], 'deployed')
                self.assertNotEqual(asked[0], asked[1])
                self.assertRegex(asked[1], '^[0-9a-f]{64}$')
        with self.assertRaises(RuntimeError):
            self.refresh([(0, {'status': 'failed', 'error': 'SupersededBeforeRemoteCommit'})])
        with self.assertRaises(RuntimeError):
            self.refresh([(0, {'status': 'failed', 'error': 'KeyError: x'}), (0, {'status': 'deployed'})])

    def test_upload_refused_twice_ends_the_release(self):
        # 23 Dec: every dispatch reset the patience clock, so eight refused uploads ran for 40 minutes
        # and kept the publisher from its rounds.
        refused = (1, 'ValueError: Site refresh deployment failed; no automatic redispatch')
        sent = (0, {'status': 'dispatched'})
        with self.assertRaisesRegex(RuntimeError, 'deployment failed'):
            self.refresh([sent, refused, sent, refused, sent, (0, {'status': 'deployed'})])
        self.setUp()
        result, _ = self.refresh([sent, refused, sent, (0, {'status': 'deployed'})])
        self.assertEqual(result['status'], 'deployed')

    def test_progress_between_errors_does_not_reset_the_patience(self):
        clock = iter(range(0, 100000, 100))
        with patch.object(ship.time, 'monotonic', lambda: next(clock)), self.assertRaisesRegex(RuntimeError, 'odd'):
            self.refresh([(1, 'ValueError: odd'), (0, {'status': 'dispatched'})] * 50)

    def test_undo_republishes_only_when_the_release_reached_the_site(self):
        import sqlite3
        state = self.root / 'state'

        def rows(table, *values):
            with sqlite3.connect(state / 'jobs.sqlite') as db:
                db.execute(f'DELETE FROM {table}')
                for row in values:
                    db.execute(f"INSERT INTO {table} VALUES({','.join('?' * len(row))})", row)
        with sqlite3.connect(state / 'jobs.sqlite') as db:
            db.execute('CREATE TABLE publications(source_commit,status)')
        rows('site_refreshes', ('1', 'c', 'failed'))
        rows('publications', ('older', 'deployed'))
        self.assertFalse(ship.reached_site(state, 'c'))
        rows('site_refreshes', ('2', 'c', 'dispatched'))
        self.assertTrue(ship.reached_site(state, 'c'))
        rows('site_refreshes')
        rows('publications', ('c', 'deployed'))
        self.assertTrue(ship.reached_site(state, 'c'))

    def tick(self, name, code, code_error=None):
        (self.root / 'ticks').mkdir(exist_ok=True)
        (self.root / 'ticks' / name).write_text(json.dumps(
            {'started': 5, 'finished': 6, 'exit_code': code, 'source_commit': 'c', 'command': 'live-tick',
             'code_error': code_error, 'result': {'status': 'idle'}}))

    def test_one_failed_round_is_not_yet_a_bad_release_but_two_are(self):
        self.tick('1.json', 1)
        self.tick('2.json', 0)
        self.assertEqual(ship.watch_tick(self.root, 'c', 1, timeout=1)['exit_code'], 0)
        self.tick('2.json', 1)
        with self.assertRaisesRegex(RuntimeError, 'exited 1'):
            ship.watch_tick(self.root, 'c', 1, timeout=1)

    def test_round_with_our_own_bug_is_refused_at_once(self):
        self.tick('1.json', 1, 'KeyError')
        self.tick('2.json', 0)
        with self.assertRaises(RuntimeError):
            ship.watch_tick(self.root, 'c', 1, timeout=1)



class OfflineSite(unittest.TestCase):
    """23 Dec: a story mid-publication made the dry round read the site back, and the stand-in had no status."""

    def test_stand_in_answers_like_a_real_server(self):
        import tempfile
        import urllib.error
        import urllib.request
        from news_mvp import publish
        from ops.rehearsal_worker import OfflineTransport
        with tempfile.TemporaryDirectory() as name:
            (Path(name) / 'recorded-live-site' / 'uutiset').mkdir(parents=True)
            (Path(name) / 'recorded-live-site' / 'uutiset' / 'index.html').write_bytes(b'sivu')
            transport = OfflineTransport(Path(name), 'a' * 40)
            with patch('urllib.request.urlopen', transport.read):
                self.assertEqual(publish._read_live('https://uutistenlukija.fi/uutiset/'), b'sivu')
                with self.assertRaises(urllib.error.HTTPError) as missing:
                    publish._read_live('https://uutistenlukija.fi/puuttuu/')
                self.assertEqual(missing.exception.code, 404)
                missing.exception.close()


class SnapshotDuringARound(unittest.TestCase):
    """A publisher round lasts up to 13 minutes; one crossing the 20 s copy is normal, not a failed release."""

    def capture(self, outcomes, timeout=1200):
        import tempfile
        with tempfile.TemporaryDirectory() as name:
            target, calls, clock = Path(name) / 'snap', [], [0.0]

            def snapshot(source, destination):
                calls.append(destination.exists())
                destination.mkdir(parents=True)
                (destination / 'half').touch()
                outcome = outcomes.pop(0) if len(outcomes) > 1 else outcomes[0]
                if isinstance(outcome, Exception):
                    raise outcome
                return outcome

            def sleep(seconds):
                clock[0] += seconds
            with patch.object(rehearse, 'snapshot', snapshot), patch.object(rehearse.time, 'sleep', sleep), \
                    patch.object(rehearse.time, 'monotonic', lambda: clock[0]):
                return rehearse.settled_snapshot('state', target, timeout), calls

    def test_copy_is_repeated_from_scratch_until_the_round_ends(self):
        moved = rehearse.RehearsalFailure('snapshot: state changed during capture; retry')
        bundle = rehearse.RehearsalFailure('snapshot: recorded bundle changed during capture; retry')
        result, calls = self.capture([moved] * 20 + [bundle, ('fence', 7)])
        self.assertEqual(result, ('fence', 7))
        self.assertEqual(calls, [False] * 22)

    def test_real_problem_and_endless_change_still_fail(self):
        with self.assertRaisesRegex(rehearse.RehearsalFailure, 'free disk'):
            self.capture([rehearse.RehearsalFailure('snapshot: insufficient free disk'), ('fence', 7)])
        with self.assertRaisesRegex(rehearse.RehearsalFailure, 'during capture'):
            self.capture([rehearse.RehearsalFailure('snapshot: state changed during capture; retry')], timeout=60)


if __name__ == '__main__':
    unittest.main()
