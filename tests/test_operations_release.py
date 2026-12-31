"""SQLite only. Never invoke a publisher, CLI, workflow or network."""
import sqlite3
import tempfile
import unittest
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import Mock

from news_mvp import release_state as state


class OperationsRelease(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(tempfile.TemporaryDirectory())
        self.path = Path(directory) / 'fixture.sqlite'
        self.db = self.connect()
        for table, key in [('publications', 'job_id'), ('site_refreshes', 'id')]:
            self.db.execute(f'CREATE TABLE {table} ({key} TEXT PRIMARY KEY, source_commit TEXT, '
                            'remote_commit TEXT, run_id INTEGER, status TEXT, error TEXT)')
            self.db.execute(f"INSERT INTO {table} VALUES ('one', 'source', 'remote', NULL, 'prepared', NULL)")
        self.db.commit()

    def connect(self):
        db = self.enterContext(closing(sqlite3.connect(self.path)))
        db.row_factory = sqlite3.Row
        return db

    def row(self, table):
        return dict(self.db.execute(f'SELECT * FROM {table}').fetchone())

    def test_interrupted_send_restart_stale_snapshot_and_reconciliation(self):
        for table in ('publications', 'site_refreshes'):
            with self.subTest(table=table):
                before = self.row(table)
                send = Mock(side_effect=TimeoutError('acknowledgement missing'))
                with self.assertRaises(TimeoutError):
                    state.dispatch(self.db, before, send)
                self.db.close()
                self.db = self.connect()
                saved = self.row(table)
                self.assertEqual('dispatching', saved['status'])
                with self.assertRaises(ValueError):
                    state.dispatch(self.db, before, send)
                with self.assertRaises(ValueError):
                    state.dispatch(self.db, saved, send)
                run = dict(databaseId=42, headSha='remote', status='completed', conclusion='success')
                self.assertEqual([], state.replay_candidates(saved, []))
                self.assertEqual([], state.replay_candidates(saved, [dict(run, headSha='wrong')]))
                self.assertEqual([], state.replay_candidates(saved, [dict(run, headSha=None)]))
                self.assertEqual([run], state.replay_candidates(saved, [run]))
                # Finding a run alone confers no deployment authority.
                self.assertEqual(saved, self.row(table))
                waiting = dict(run, status='in_progress', conclusion=None)
                self.assertEqual([waiting], state.observe(self.db, saved, [waiting]))
                self.assertEqual('dispatched', self.row(table)['status'])
                self.assertEqual(42, self.row(table)['run_id'])
                self.assertEqual([run], state.observe(self.db, self.row(table), [run]))
                with state.record(self.db, saved):
                    self.db.execute(f"UPDATE {table} SET status='deployed'")
                self.assertEqual(['dispatching', 'dispatched', 'deployed'],
                                 [r[0] for r in self.db.execute(
                                     'SELECT status FROM release_events WHERE kind=? ORDER BY sequence', (table,))])
                send.assert_called_once_with()

    def test_old_failed_run_cannot_trigger_second_redispatch_when_ack_lost(self):
        send = Mock(side_effect=TimeoutError())
        with self.assertRaises(TimeoutError):
            state.dispatch(self.db, self.row('publications'), send, answered=17)
        row = self.row('publications')
        old = dict(databaseId=17, headSha='remote', conclusion='startup_failure')
        new = dict(old, databaseId=18, conclusion='success')
        for status in ('dispatching', 'unknown'):
            row['status'] = status
            self.assertEqual([], state.replay_candidates(row, [old]))
            self.assertEqual([], state.replay_candidates(row, [dict(new, databaseId=16)]))
            self.assertEqual([], state.replay_candidates(row, [dict(old, conclusion='failure')]))
            self.assertEqual([new, old], state.replay_candidates(row, [new, old]))
        send.assert_called_once_with()

    def age(self, minutes):
        when = (datetime.now(timezone.utc) - timedelta(minutes=minutes)).isoformat()
        with self.db:
            self.db.execute('UPDATE release_events SET recorded_at=?', (when,))

    def test_send_cut_off_midway_is_prepared_again_only_after_the_wait(self):
        """A stopped publisher leaves 'dispatching' with no error text at all."""
        for table in ('publications', 'site_refreshes'):
            with self.subTest(table=table):
                with self.assertRaises(SystemExit):
                    state.dispatch(self.db, self.row(table), Mock(side_effect=SystemExit()))
                self.assertEqual([], state.settle(self.db, self.row(table), [], 3))
                self.assertEqual('dispatching', self.row(table)['status'])
                self.age(11)
                row = self.row(table)
                self.assertEqual([], state.settle(self.db, row, [], 3))
                self.assertEqual(row, self.row(table))
                self.assertEqual('prepared', row['status'])
                self.assertTrue(row['error'].startswith('DispatchRefused 1: '))

    def test_acknowledged_release_is_never_sent_again_by_the_wait(self):
        row = self.row('publications')
        state.dispatch(self.db, row, Mock())
        for status in ('dispatched', 'unknown'):
            with state.record(self.db, row):
                self.db.execute('UPDATE publications SET status=?', (status,))
        self.age(60)
        self.assertEqual([], state.settle(self.db, self.row('publications'), [], 3))
        self.assertEqual('unknown', self.row('publications')['status'])

    def test_answered_failed_run_is_kept_when_the_send_is_repeated(self):
        with self.assertRaises(TimeoutError):
            state.dispatch(self.db, self.row('publications'), Mock(side_effect=TimeoutError()), answered=17)
        old = dict(databaseId=17, headSha='remote', conclusion='startup_failure')
        self.assertEqual([], state.settle(self.db, self.row('publications'), [old], 3))
        self.age(11)
        row = self.row('publications')
        self.assertEqual([old], state.settle(self.db, row, [old], 3))
        self.assertEqual(('prepared', 17), (row['status'], row['run_id']))
        newer = dict(old, databaseId=18, conclusion='success')
        with self.assertRaises(TimeoutError):
            state.dispatch(self.db, row, Mock(side_effect=TimeoutError()), answered=17)
        self.age(11)
        row = self.row('publications')
        self.assertEqual([newer, old], state.settle(self.db, row, [newer, old], 3))
        self.assertEqual(('dispatched', 18), (row['status'], row['run_id']))

    def test_readback_of_known_success_is_distinct_from_new_dispatch_discovery(self):
        row = dict(status='unknown', remote_commit='remote', run_id=42)
        success = dict(databaseId=42, status='completed', conclusion='success')
        self.assertEqual([success], state.replay_candidates(row, [success]))
        self.assertEqual([], state.replay_candidates(row, [dict(success, headSha='wrong')]))
        self.assertEqual([], state.replay_candidates(row, [dict(success, databaseId=43)]))
        self.assertEqual([], state.replay_candidates(dict(row, status='dispatching'), [success]))
        self.assertEqual([], state.replay_candidates(dict(row, run_id=None), [success]))

    def test_error_and_retry_records_remain_distinct_after_requeue(self):
        before = self.row('publications')
        for status, note in [('prepared', 'DispatchRefused 3: refused'),
                             ('unknown', 'Network error'),
                             ('failed', 'ConfirmedCompletedRunFailure'), ('preparing', None)]:
            with state.record(self.db, before):
                self.db.execute('UPDATE publications SET status=?,error=?', (status, note))
        events = self.db.execute('SELECT * FROM release_events ORDER BY sequence').fetchall()
        self.assertEqual(['DispatchRefused', None, None, None], [r['retry_kind'] for r in events])
        self.assertEqual(3, events[0]['retry_count'])
        self.assertEqual('refused', events[0]['retry_error'])
        self.assertEqual([None, 'Network error', None, None], [r['diagnostic'] for r in events])
        self.assertEqual([None, None, 'ConfirmedCompletedRunFailure', None],
                         [r['terminal_error'] for r in events])

    def test_historical_marker_is_a_receipt_and_is_never_rewritten(self):
        row = dict(status='deployed', error='Dispatched 2026-11-11T21:31:01+00:00 lost=1 startup=12')
        fields = state.fields(row)
        self.assertEqual(('2026-11-11T21:31:01+00:00', 1, 12),
                         (fields['dispatched_at'], fields['retry_count'], fields['answered_run']))
        for key in ('diagnostic', 'terminal_error', 'retry_error'):
            self.assertIsNone(fields[key])
        self.assertTrue(row['error'].startswith('Dispatched'))
        self.assertEqual('2026-12-01', state.fields(dict(status='dispatched', error='Dispatched:2026-12-01'))['dispatched_at'])

    def test_network_failure_is_uncertain_and_acknowledged_row_needs_a_retry_decision(self):
        for detail in ('connection reset by peer', 'timeout', 'HTTP 408', 'HTTP 502', 'HTTP 504'):
            self.assertFalse(state.explicit_refusal(1, detail))
        self.assertFalse(state.explicit_refusal(-9, 'HTTP 403'))
        self.assertTrue(state.explicit_refusal(1, 'HTTP 503: Service Unavailable'))
        self.assertTrue(state.explicit_refusal(1, 'gh: permission denied (HTTP 403)'))
        with self.db:
            self.db.execute("""UPDATE publications SET status='dispatched',
                             error='Dispatched 2026-11-11T21:31:01+00:00 lost=0'""")
        row = self.row('publications')
        send = Mock()
        with self.assertRaises(ValueError):
            state.dispatch(self.db, row, send)
        send.assert_not_called()
        state.dispatch(self.db, row, send, lost_retry=1)
        send.assert_called_once_with()

    def test_failed_evidence_write_rolls_back_intent_without_sending(self):
        self.db.execute('CREATE TABLE release_events (wrong TEXT)')
        with self.assertRaises(sqlite3.OperationalError):
            state.dispatch(self.db, self.row('publications'), lambda: self.fail('unexpected send'))
        self.assertEqual('prepared', self.row('publications')['status'])
