"""Transactional release observations shared by article and refresh writers.

Keep the exact legacy rows (including retry markers needed by older binaries).
New observations are append-only and never drive approval or live verification.
"""
from contextlib import contextmanager
from datetime import datetime, timezone
import re
import sys


SCHEMA = """CREATE TABLE IF NOT EXISTS release_events (
    sequence INTEGER PRIMARY KEY, recorded_at TEXT NOT NULL,
    kind TEXT NOT NULL, release_id TEXT NOT NULL, source_commit TEXT NOT NULL,
    remote_commit TEXT, run_id INTEGER, status TEXT NOT NULL, attempts INTEGER,
    dispatched_at TEXT, answered_run INTEGER,
    retry_kind TEXT, retry_count INTEGER, retry_error TEXT,
    diagnostic TEXT, terminal_error TEXT
)"""
DISPATCH = re.compile(r'Dispatched[: ]+(\S+)(?: lost=(\d+))?(?: startup=(\d+))?')
RETRY = re.compile(r'(RefUpdateRetry|DispatchRefused|OrphanCommit|Transient|Deferred)(?: (\d+))?: (.*)')


def fields(row):
    """Also usable on untouched pre-upgrade rows. Never count dispatch as failure."""
    row = dict(row)
    status, note = row['status'], row.get('error') or ''
    result = dict(dispatched_at=None, answered_run=None, retry_kind=None,
                  retry_count=None, retry_error=None, diagnostic=None, terminal_error=None)
    dispatch = DISPATCH.fullmatch(note)
    retry = RETRY.fullmatch(note)
    if status == 'failed':
        result['terminal_error'] = note if note and not dispatch else 'UnspecifiedFailure'
    elif dispatch:
        result['dispatched_at'] = dispatch[1]
        if dispatch[3]:
            result['answered_run'] = int(dispatch[3])
        if int(dispatch[2] or 0):
            result.update(retry_kind='lost_dispatch', retry_count=int(dispatch[2]))
    elif status == 'dispatching':
        result['answered_run'] = row.get('run_id')
        if note and not retry and not note.startswith('StartupFailure:'):
            result['diagnostic'] = note
    elif status != 'deployed':
        if retry:
            result.update(retry_kind=retry[1], retry_count=int(retry[2] or 0), retry_error=retry[3])
        elif note.startswith('StartupFailure:'):
            result.update(retry_kind='startup_failure', answered_run=row.get('run_id'))
        elif note:
            result['diagnostic'] = note
    return result


def _identity(row):
    if 'job_id' in row:
        return 'publications', 'job_id', row['job_id']
    return 'site_refreshes', 'id', row['id']


@contextmanager
def record(db, row):
    """Write a transition and its structured evidence in the same transaction."""
    table, key, identifier = _identity(row)
    with db:
        yield
        saved = dict(db.execute(f'SELECT * FROM {table} WHERE {key}=?', (identifier,)).fetchone())
        db.execute(SCHEMA)
        db.execute('CREATE INDEX IF NOT EXISTS release_event_lookup '
                   'ON release_events(kind, release_id, remote_commit, sequence)')
        db.execute('''INSERT INTO release_events
            (recorded_at,kind,release_id,source_commit,remote_commit,run_id,status,attempts,
             dispatched_at,answered_run,retry_kind,retry_count,retry_error,diagnostic,terminal_error)
            VALUES (:recorded_at,:kind,:release_id,:source_commit,:remote_commit,:run_id,:status,:attempts,
                    :dispatched_at,:answered_run,:retry_kind,:retry_count,:retry_error,:diagnostic,:terminal_error)''',
            dict(recorded_at=datetime.now(timezone.utc).isoformat(), kind=table, release_id=identifier,
                 source_commit=saved['source_commit'], remote_commit=saved['remote_commit'],
                 run_id=saved['run_id'], status=saved['status'], attempts=saved.get('attempts'),
                 **fields(saved)))


def explicit_refusal(returncode, detail):
    # Preserve the measured, bounded HTTP 503 Service Unavailable case.
    # A client timeout, signal, dropped response or ambiguous gateway error
    # supplies no evidence that the remote did not start a workflow.
    return returncode > 0 and bool(re.search(
        r'\bHTTP (?:4(?!08|99)\d\d|503: Service Unavailable)\b', detail, re.I))


def dispatch(db, row, send, *, answered=None, lost_retry=0):
    """Persist intent before the only non-idempotent call. A stale claim cannot send."""
    table, key, identifier = _identity(row)
    if not row['remote_commit'] or row['status'] not in ('prepared', 'dispatched'):
        raise ValueError('Unresolved or invalid dispatch intent')
    if row['status'] == 'dispatched' and not answered:
        marker = DISPATCH.fullmatch(row.get('error') or '')
        if not marker or not marker[2] or lost_retry != int(marker[2]) + 1:
            raise ValueError('Missing bounded retry decision')
    with record(db, row):
        changed = db.execute(
            f"UPDATE {table} SET status='dispatching',run_id=?,error=NULL WHERE {key}=? "
            "AND remote_commit=? AND status=? AND run_id IS ? AND (status!='dispatched' OR error IS ?)",
            (answered, identifier, row['remote_commit'], row['status'], row.get('run_id'), row.get('error')))
        if changed.rowcount != 1:
            raise ValueError('Release changed before dispatch')
    send()


def replay_candidates(row, runs):
    """An uncertain send can only observe its exact commit. No time-based retry.

    A redispatch whose acknowledgement vanished may still see the previous
    failed run. Never answer that same failure twice. Keep all older runs
    for the existing retry limits once a new run is actually visible.
    """
    if row['status'] not in ('dispatching', 'unknown'):
        return runs
    # matching_runs filters provider results on the exact SHA. A previously
    # bound successful run can also be represented by ID alone on readback
    # retry. That is distinct from discovering a run after an uncertain send.
    def same_release(run):
        if 'headSha' in run:
            return run['headSha'] == row['remote_commit']
        return (row['status'] == 'unknown' and row.get('run_id') is not None
                and run.get('databaseId') == row['run_id']
                and run.get('status') == 'completed' and run.get('conclusion') == 'success')

    exact = [run for run in runs if same_release(run)]
    if exact and row.get('run_id'):
        if exact[0]['databaseId'] < row['run_id']:
            return []
        if exact[0]['databaseId'] == row['run_id']:
            # An unknown readback may recover on that same successful run.
            if row['status'] == 'dispatching' or exact[0].get('conclusion') != 'success':
                return []
    return exact


def observe(db, row, runs):
    """Resolve a lost acknowledgement to a visible run, never directly to deployed."""
    runs = replay_candidates(row, runs)
    if runs and row['status'] in ('dispatching', 'unknown'):
        table, key, identifier = _identity(row)
        run_id = runs[0]['databaseId']
        with record(db, row):
            changed = db.execute(
                f"UPDATE {table} SET status='dispatched',run_id=?,error=NULL WHERE {key}=? "
                "AND remote_commit=? AND status=? AND run_id IS ?",
                (run_id, identifier, row['remote_commit'], row['status'], row.get('run_id')))
            if changed.rowcount != 1:
                raise ValueError('Release changed during reconciliation')
        row.update(status='dispatched', run_id=run_id, error=None)
    return runs


UNCONFIRMED_WAIT_SECONDS = 600


def settle(db, row, runs, limit):
    """observe(), then end the wait for a dispatch that nobody confirmed.

    31 Dec 2026 real case: article 38771742, commit 06c7ce4d. `gh workflow run` exited 1
    within a second, without an HTTP refusal we recognise, so the release waited in
    'unknown' for a run that GitHub never had. An uncertain send may have started a run,
    so it is first given UNCONFIRMED_WAIT_SECONDS to appear (a run is listed within seconds
    of its dispatch). After that the row goes back to 'prepared' and the caller sends again.
    Should the first run still turn up, the same commit is deployed twice, which changes
    nothing for readers. A publisher killed between the intent and the send ends here too.
    At most `limit` sends per commit; after that the row stays put and the monitor reports it.
    """
    seen = observe(db, row, runs)
    if seen or row['status'] not in ('dispatching', 'unknown') or not row['remote_commit']:
        return seen
    table, key, identifier = _identity(row)
    db.execute(SCHEMA)
    events = db.execute('SELECT recorded_at,status,diagnostic FROM release_events WHERE kind=? AND release_id=? '
                        'AND remote_commit=? ORDER BY sequence', (table, identifier, row['remote_commit'])).fetchall()
    # A failure noted on a row that stays 'dispatching' is not another send.
    sends = [number for number, event in enumerate(events) if event[1] == 'dispatching' and event[2] is None]
    if not sends or len(sends) >= limit:
        return seen
    if any(event[1] not in ('dispatching', 'unknown') for event in events[sends[-1]:]):
        return seen  # Acknowledged: a later readback problem, not an uncertain send.
    waited = (datetime.now(timezone.utc) - datetime.fromisoformat(events[sends[-1]][0])).total_seconds()
    if waited < UNCONFIRMED_WAIT_SECONDS:
        return seen
    note = (f"DispatchRefused {len(sends)}: no deploy run appeared after an unconfirmed dispatch "
            f"({(row.get('error') or 'interrupted')[:200]})")
    with record(db, row):
        changed = db.execute(
            f"UPDATE {table} SET status='prepared',error=? WHERE {key}=? "
            "AND remote_commit=? AND status=? AND run_id IS ?",
            (note, identifier, row['remote_commit'], row['status'], row.get('run_id')))
        if changed.rowcount != 1:
            raise ValueError('Release changed during reconciliation')
    row.update(status='prepared', error=note)
    print('Unconfirmed deploy dispatch: no run appeared, sending again', file=sys.stderr, flush=True)
    return runs
