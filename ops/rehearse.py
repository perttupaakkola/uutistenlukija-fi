#!/usr/bin/env python3
"""Rehearse an exact commit on a disposable snapshot; never change live state."""
import argparse
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import resource
import signal
import shutil
import sqlite3
import subprocess
import tempfile
import time

try:
    from .release import PYTHON, archive, atomic_json, git, sha
except ImportError:
    from release import PYTHON, archive, atomic_json, git, sha

DEFAULT_STATE = Path('/home/pertt/.local/share/uutistenlukija')
MAX_BYTES = 4 * 1024**3
SNAPSHOT_DIRS = ('intake', 'cutover', 'junavahti', 'history', 'deployments',
                 'site-refresh-deployments', 'source-corrections', 'image-rejections',
                 'image-concept-refusals', 'source-news-rights')
SNAPSHOT_FILES = ('steady-state-policy.json', 'frontpage-data.json', 'release.json',
                  'current-facts-published.json', 'source-outages.json', 'sttinfo-directory.json')


class RehearsalFailure(RuntimeError):
    pass


def capture_fingerprint(state):
    """Queue/policy fence for the short activation lock, without touching lock files."""
    state = Path(state)
    h = hashlib.sha256()
    with sqlite3.connect(f'file:{state / "jobs.sqlite"}?mode=ro', uri=True) as db:
        db.execute('BEGIN')
        for table in ('jobs', 'publications', 'site_refreshes', 'image_backfill_batches', 'article_addresses'):
            if db.execute('SELECT 1 FROM sqlite_master WHERE name=?', (table,)).fetchone():
                # All rows matter: a newly completed article changes the full render too.
                for row in db.execute(f'SELECT * FROM {table} ORDER BY rowid'):
                    h.update(json.dumps(row, sort_keys=True).encode())
    for name in SNAPSHOT_FILES:
        p = state / name
        if p.exists():
            h.update(name.encode() + p.read_bytes())
    for name in ('day.json', 'history.json', 'published.json'):
        p = state / 'junavahti' / name
        if p.exists():
            h.update(name.encode() + p.read_bytes())
    return h.hexdigest()


def policy_bindings(value):
    """Only policy/grammar digests, including old nested publication bases."""
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except ValueError:
            return {}
    if isinstance(value, dict):
        return {k: (v if ('policy' in k or 'grammar' in k) and
                       ('sha' in k or 'digest' in k) else policy_bindings(v))
                for k, v in value.items()
                if (('policy' in k or 'grammar' in k) and ('sha' in k or 'digest' in k))
                or policy_bindings(v)}
    if isinstance(value, list):
        return [v for item in value if (v := policy_bindings(item))]
    return {}


def active_rows(state):
    rows = []
    with sqlite3.connect(f'file:{Path(state) / "jobs.sqlite"}?mode=ro', uri=True) as db:
        db.row_factory = sqlite3.Row
        db.execute('BEGIN')
        tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        terminal_jobs = set()
        if 'publications' in tables:
            terminal_jobs = {r[0] for r in db.execute(
                "SELECT job_id FROM publications WHERE status IN ('deployed','failed')")}
        for table in ('jobs', 'publications', 'site_refreshes', 'image_backfill_batches'):
            if table not in tables:
                continue
            for row in db.execute(f'SELECT * FROM {table}'):
                row = dict(row)
                identity = row.get('id', row.get('job_id', row.get('batch_id')))
                if row.get('status') in ('deployed', 'failed', 'rejected', 'cancelled'):
                    continue
                if table == 'jobs' and identity in terminal_jobs:
                    continue
                rows.append([table, identity, row.get('status'), policy_bindings(row)])
    return sorted(rows, key=lambda row: (row[0], str(row[1])))


def fingerprint(state):
    """Activation fence: policy and unfinished ownership, never weather/history."""
    policy = Path(state) / 'steady-state-policy.json'
    data = [policy.read_text() if policy.exists() else None, active_rows(state)]
    return hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()


def pending_artifacts(state):
    """Unknown dispatches belong to the current publisher until it captures evidence."""
    state = Path(state)
    missing = []
    if not (state / 'jobs.sqlite').is_file():
        return missing  # snapshot() supplies the missing-database diagnostic
    with sqlite3.connect(f'file:{state / "jobs.sqlite"}?mode=ro', uri=True) as db:
        tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        for table, kind in (('site_refreshes', 'site-refresh-deployments'), ('publications', 'deployments')):
            if table not in tables:
                continue
            columns = {r[1] for r in db.execute(f'PRAGMA table_info({table})')}
            if 'remote_commit' not in columns:
                continue
            # 31 Dec 2026: a release waiting for a second dispatch ('unknown', then 'prepared') was not
            # on a list of status names here, so the rehearsal refused its missing artifact at once.
            for commit, in db.execute(f"SELECT remote_commit FROM {table} WHERE status NOT IN "
                                      "('deployed','failed') AND remote_commit IS NOT NULL"):
                found = False
                for path in (state / kind).glob('*/live-deployment.json'):
                    try:
                        recorded = json.loads(path.read_text())
                    except (OSError, ValueError):
                        continue  # An artifact still being captured remains pending.
                    if recorded.get('remote_commit') == commit:
                        found = True
                        break
                if not found:
                    missing.append(table + ':' + commit)
    return missing


def wait_for_state(check, reason, timeout=1200, interval=5):
    deadline = time.monotonic() + timeout
    announced = False
    while True:
        pending = check()
        if not pending:
            return
        if not announced:
            print('WAIT: ' + reason + ': ' + str(pending), flush=True)
            announced = True
        if time.monotonic() >= deadline:
            raise RehearsalFailure(reason + ' stayed stuck for ' + str(timeout) + ' seconds: ' + str(pending))
        time.sleep(min(interval, max(0, deadline - time.monotonic())))


def disk_bytes(root):
    return sum(p.stat().st_size for p in Path(root).rglob('*') if p.is_file() and not p.is_symlink())


def sqlite_backup(source, target, deadline=60):
    started = time.monotonic()
    def progress(status, remaining, total):
        if time.monotonic() - started > deadline:
            raise RehearsalFailure('snapshot: SQLite backup exceeded 60 seconds')
        if total * 4096 > MAX_BYTES // 2:
            raise RehearsalFailure('snapshot: SQLite exceeds disk budget')
    with sqlite3.connect(f'file:{source}?mode=ro', uri=True) as src, sqlite3.connect(target) as dst:
        src.backup(dst, pages=512, progress=progress)


def seed_render(recorded, target, copy_file):
    """Preserve deployed page/rendition state without copying large original media.

    Renditions rejects linked assets and validates their content addresses. Copy
    only these small derived JPEGs; the ordinary renderer materializes originals
    from the existing read-only media reference. All copies share the input cap.
    """
    recorded, target = Path(recorded), Path(target)
    binary = {'.jpg', '.jpeg', '.png', '.webp', '.woff', '.woff2', '.ico'}
    for path in recorded.rglob('*'):
        if not path.is_file():
            continue
        relative = path.relative_to(recorded)
        if path.suffix.lower() in binary and relative.parts[:2] not in (('mvp-assets', 'responsive'), ('mvp-assets', 'versioned')):
            continue
        copy_file(path, target / relative)


def snapshot(source, target, budget=MAX_BYTES // 2):
    source, target = Path(source).resolve(), Path(target).resolve()
    target.mkdir(parents=True, exist_ok=True)
    if shutil.disk_usage(target).free < MAX_BYTES + 512 * 1024**2:
        raise RehearsalFailure('snapshot: insufficient free disk for bounded rehearsal and reserve')
    before = capture_fingerprint(source)
    used = 0
    def copy_file(src, dst):
        nonlocal used
        size = src.stat().st_size
        used += size
        if used > budget:
            raise RehearsalFailure('snapshot: state exceeds byte budget')
        dst.parent.mkdir(parents=True, exist_ok=True)
        stat = src.stat()
        shutil.copyfile(src, dst)
        os.utime(dst, ns=(stat.st_atime_ns, stat.st_mtime_ns))
    sqlite_backup(source / 'jobs.sqlite', target / 'jobs.sqlite')
    used += (target / 'jobs.sqlite').stat().st_size
    for name in SNAPSHOT_FILES:
        if (source / name).is_file():
            copy_file(source / name, target / name)
    for name in SNAPSHOT_DIRS:
        for path in (source / name).rglob('*'):
            if path.is_file():
                copy_file(path, target / path.relative_to(source))
    # Freeze old HTML/data for an in-flight deployment's readback. Content-addressed
    # binary assets are referenced read-only rather than copying the media archive.
    for path in (source / 'live-site').rglob('*'):
        if not path.is_file():
            continue
        dst = target / 'recorded-live-site' / path.relative_to(source / 'live-site')
        if path.suffix.lower() in ('.jpg', '.jpeg', '.png', '.webp', '.woff', '.woff2', '.ico'):
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.symlink_to(path.resolve())
        else:
            copy_file(path, dst)
    # Media is content-addressed. Only references are shared; the worker's write
    # guard resolves links and refuses ALL writes outside scratch, including media.
    if (source / 'media').exists():
        (target / 'media').symlink_to((source / 'media').resolve(), target_is_directory=True)
    # The publisher renders before updating its DB checkpoint. Comparing the
    # copied page set with the frozen exact-bundle manifest detects a render
    # crossing this snapshot even when no DB row has changed yet.
    recorded = target / 'recorded-live-site'
    if (target / 'release.json').is_file():
        files = json.loads((target / 'release.json').read_text())['files']
        actual = {str(p.relative_to(recorded)) for p in recorded.rglob('*') if p.is_file()}
        if actual != set(files) or any(sha(recorded / name) != expected for name,expected in files.items()):
            raise RehearsalFailure('snapshot: recorded bundle changed during capture; retry')
    seed_render(recorded, target / 'live-site', copy_file)
    if before != capture_fingerprint(source):
        raise RehearsalFailure('snapshot: state changed during capture; retry')
    return fingerprint(target), used


@contextmanager
def workspace(parent=None):
    with tempfile.TemporaryDirectory(prefix='uutis-rehearse-', dir=parent) as temporary:
        yield Path(temporary)


def settled_snapshot(source, target, timeout=1200):
    """A publisher round crossing the copy is normal. Start the copy over until it stands still."""
    deadline = time.monotonic() + timeout
    while True:
        try:
            return snapshot(source, target)
        except RehearsalFailure as error:
            if 'changed during capture' not in str(error) or time.monotonic() >= deadline:
                raise
        shutil.rmtree(target)
        time.sleep(20)


def reader_gate(snap, output, cache, accept=None, run=subprocess.run):
    """Would readers get something worse than what is live? See ops/READER-CHECK.md.

    Both sides are measured with the same clock. A fault that is already live is reported, never
    refused. ACCEPT is a reviewed reason for lesser findings; severe ones cannot be accepted.
    """
    try:
        from .reader_policy import UNMEASURED
    except ImportError:
        from reader_policy import UNMEASURED
    for attempt in range(2):
        folder = Path(output) / str(attempt)
        shutil.rmtree(folder, ignore_errors=True)
        proc = run([PYTHON, '-B', str(Path(__file__).with_name('reader_check.py')), str(snap / 'live-site'),
                    '--mode', 'release', '--old', str(snap / 'recorded-live-site'),
                    '--output', str(folder), '--cache', str(cache)], capture_output=True, text=True, timeout=900,
                   env=dict(os.environ, UUTIS_READER_SLOT='release'))
        try:
            report = json.loads((folder / 'report.json').read_text())
        except (OSError, ValueError):
            report = {'ok': False, 'findings': [{'rule': 'checker-failed', 'refusal': 'severe',
                                                 'message': (proc.stderr or proc.stdout or 'no report')[-300:]}]}
        if report['ok'] or not all(f['rule'] in UNMEASURED for f in report['findings']):
            break
    result = {'ok': True, 'seconds': report.get('elapsed_seconds'), 'cases': len(report.get('cases', [])),
              'already_live': [{k: f.get(k) for k in ('rule', 'page', 'message')}
                               for f in report.get('remaining_findings', []) if f.get('already_live')]}
    if not report['ok']:
        severe = [f for f in report['findings'] if f.get('refusal', 'severe') == 'severe']
        if severe or not accept:
            shown = '; '.join(f"{f['rule']} on {f.get('page', '?')} ({f.get('width', '?')} px): {str(f.get('message'))[:120]}"
                              for f in (severe or report['findings'])[:5])
            raise RehearsalFailure(f"reader check: {len(report['findings'])} worse than live, evidence {folder}: {shown}")
        result.update(accepted=accept, accepted_findings=report['findings'])
    for picture in Path(output).rglob('*.png'):
        picture.unlink()
    return result


def rehearse(repo, commit, config, *, state=None, policy=None, receipt=None,
             chromium=None, historical_chart=False, content_only=False, scratch_parent=None,
             delta=False, changed_pages=None, wait_timeout=1200, reader_accept=None):
    repo, config = Path(repo).resolve(), Path(config).resolve()
    commit = git(repo, 'rev-parse', '--verify', commit + '^{commit}')
    raw = json.loads(config.read_text())
    state = Path(state or (config.parent / raw['state_dir'])).resolve()
    effective_policy = Path(policy) if policy else config.parent / Path(
        raw.get('policy_file') or state / 'steady-state-policy.json')
    started = time.monotonic()
    result = {'ok': False, 'commit': commit, 'historical_chart': historical_chart,
              'config_sha256': sha(config), 'lane': 'delta' if delta else ('content' if content_only else 'full')}
    try:
        phase_started = time.monotonic()
        if not historical_chart:
            wait_for_state(lambda: pending_artifacts(state), 'in-flight deployment awaiting recorded artifact',
                           timeout=wait_timeout)
        result['wait_seconds'] = round(time.monotonic()-phase_started,3)
        with workspace(scratch_parent) as scratch:
            candidate, snap = scratch / 'candidate', scratch / 'snapshot'
            archive(repo, commit, candidate)
            phase_started = time.monotonic()
            fence, size = settled_snapshot(state, snap, wait_timeout)
            result['snapshot_seconds'] = round(time.monotonic()-phase_started,3)
            result.update(state_fingerprint=fence, snapshot_bytes=size)
            if effective_policy.resolve() != (state / 'steady-state-policy.json').resolve():
                shutil.copyfile(effective_policy, snap / 'steady-state-policy.json')
            result['policy_sha256'] = sha(snap / 'steady-state-policy.json')
            raw.update(state_dir=str(snap), output_dir=str(scratch / 'private-site'))
            raw.pop('policy_file', None)
            cfg = scratch / 'config.json'
            cfg.write_text(json.dumps(raw))
            # The harness is trusted orchestration code, the imports come only from
            # the candidate archive. No candidate subprocess can escape the guards.
            command = [PYTHON, '-B', str(Path(__file__).with_name('rehearsal_worker.py')),
                       str(candidate), str(cfg), commit, str(scratch), str(MAX_BYTES)]
            if historical_chart:
                command.append('--historical-chart')
            if content_only:
                command.append('--content-only')
            if delta:
                command.append('--delta')
            env = {k: v for k, v in os.environ.items()
                   if k in ('PATH', 'LANG', 'LC_ALL', 'TZ')}
            env['HOME'] = str(scratch)
            phase_started = time.monotonic()
            proc = subprocess.run(command, cwd=candidate, env=env, capture_output=True,
                                  text=True, timeout=1200)
            result['worker_seconds'] = round(time.monotonic()-phase_started,3)
            report_path = scratch / 'worker-result.json'
            if not report_path.is_file():
                detail = (proc.stderr.strip().splitlines() or ['worker terminated without receipt'])[-1]
                raise RehearsalFailure('worker: ' + detail[:500])
            report = json.loads(report_path.read_text())
            result['worker'] = report
            if not report['ok']:
                raise RehearsalFailure(report['reason'])
            if proc.returncode:
                raise RehearsalFailure('worker: nonzero exit ' + str(proc.returncode))
            if disk_bytes(scratch) > MAX_BYTES:
                raise RehearsalFailure('snapshot: disk budget exceeded')
            try:
                from .browser_check import check_pages
            except ImportError:
                from browser_check import check_pages
            if not delta:
                pages = changed_pages if changed_pages is not None else report['pages']
                phase_started = time.monotonic()
                result['browser'] = check_pages(snap / 'live-site', pages, chromium=chromium)
                result['browser_seconds'] = round(time.monotonic()-phase_started,3)
                if not content_only and not historical_chart:
                    evidence = Path(receipt).parent / 'reader' if receipt else scratch / 'reader'
                    cache = Path(receipt).parent / 'reader-cache' if receipt else scratch / 'reader-cache'
                    result['reader'] = reader_gate(snap, evidence, cache, accept=reader_accept)
            result['ok'] = True
    except Exception as error:
        result['reason'] = str(error) or type(error).__name__
        if hasattr(error, 'report'):
            result['browser'] = error.report
    result['seconds'] = round(time.monotonic() - started, 3)
    if receipt:
        atomic_json(receipt, result)
    return result


def main():
    def interrupted(signum, frame):
        raise KeyboardInterrupt('rehearsal interrupted')
    signal.signal(signal.SIGTERM, interrupted)
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('commit')
    p.add_argument('--repo', type=Path, default=Path(__file__).resolve().parent.parent)
    p.add_argument('--config', type=Path, default=Path('config.json'))
    p.add_argument('--state', type=Path)
    p.add_argument('--policy', type=Path, help='explicitly reviewed policy that will be installed')
    p.add_argument('--receipt', type=Path)
    p.add_argument('--chromium', type=Path)
    p.add_argument('--historical-chart', action='store_true', help='reconstruct 23 Dec batch; NEVER authorizes shipping')
    p.add_argument('--content-only', action='store_true')
    p.add_argument('--delta', action='store_true', help='authorize/in-flight/dry tick; reuse prior full evidence')
    p.add_argument('--reader-accept', metavar='REASON', help='reviewed reason for lesser reader findings')
    p.add_argument('--wait-timeout', type=float, default=1200)
    a = p.parse_args()
    try:
        result = rehearse(a.repo, a.commit, a.config, state=a.state, policy=a.policy,
                          receipt=a.receipt, chromium=a.chromium, historical_chart=a.historical_chart,
                          content_only=a.content_only, delta=a.delta, wait_timeout=a.wait_timeout, reader_accept=a.reader_accept)
    except KeyboardInterrupt:
        print('REHEARSAL FAILED: interrupted; scratch cleaned')
        return 1
    except Exception as error:
        print('REHEARSAL FAILED: ' + str(error))
        if a.receipt:
            atomic_json(a.receipt, {'ok': False, 'commit': a.commit, 'reason': str(error)})
        return 1
    print('REHEARSAL OK' if result['ok'] else 'REHEARSAL FAILED: ' + result['reason'])
    return 0 if result['ok'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
