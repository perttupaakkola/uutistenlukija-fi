#!/usr/bin/env python3
"""One serialized, resumable route from a branch to live. Default: prepare only.

No tests or rehearsal hold controller.lock. --execute is for a future, explicitly
authorized cut-over; this worker must not use it against production.
"""
import argparse
import ast
from contextlib import contextmanager
import hashlib
import json
import re
from pathlib import Path
import shutil
import subprocess
import tempfile
import time

try:
    from . import release, rehearse, ship_source, ship_policy
except ImportError:
    import release
    import rehearse
    import ship_source, ship_policy


class MainMoved(RuntimeError):
    pass


def run_group(command, timeout):
    """A timed-out release step takes its publisher child with it: no orphan keeps the lock."""
    import os
    import signal
    with subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                          start_new_session=True) as proc:
        try:
            out, err = proc.communicate(timeout=timeout)
        except BaseException:
            os.killpg(proc.pid, signal.SIGTERM)
            try:
                proc.communicate(timeout=20)
            except subprocess.TimeoutExpired:
                os.killpg(proc.pid, signal.SIGKILL)
                proc.communicate()
            raise
    return subprocess.CompletedProcess(command, proc.returncode, out, err)


def note_refresh_error(root, commit, line):
    """Keep the reason even when the retry succeeds. Long unbroken strings may be tokens: leave them out."""
    import re
    path = Path(root) / 'refresh-errors.log'
    line = re.sub(r'[A-Za-z0-9_\-+/=.]{32,}', '[long value]', line)
    old = path.read_text().splitlines()[-199:] if path.exists() else []
    path.write_text('\n'.join([*old, time.strftime('%Y-%m-%dT%H:%M:%SZ ', time.gmtime()) + commit[:11] + ' ' + line]) + '\n')


def settled_pages(check, origin, pages, tries=4, pause=60):
    """Edge servers take minutes to agree and outside pictures blink. Undo only what stays broken."""
    for attempt in range(tries):
        try:
            return check(origin, pages)
        except Exception:
            if attempt == tries - 1:
                raise
            time.sleep(pause)


def approve_released_policy(root, target, standard):
    """The policy that just proved itself live is the approved one the next release starts from."""
    new, standard = (Path(target) / 'approved-policy.json').read_bytes(), Path(standard)
    old = standard.read_bytes()
    if new == old:
        return
    history = Path(root) / 'policy-history' / (str(time.time_ns()) + '.json')
    history.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    history.write_bytes(old)
    temporary = standard.with_name('.' + standard.name + '.new')
    temporary.write_bytes(new)
    temporary.replace(standard)


try:
    from .content_lane import content_only
except ImportError:
    from content_lane import content_only


@contextmanager
def candidate_tree(repo, branch, main, parent):
    """Never merge into a checked-out main, or change the editable checkout."""
    path = Path(parent) / 'candidate'
    if path.exists():
        subprocess.run(['git', 'worktree', 'remove', '--force', str(path)], cwd=repo, check=True,
                       stdout=subprocess.DEVNULL)
    subprocess.run(['git', '-c', 'core.hooksPath=/dev/null', 'worktree', 'add', '--detach', str(path), branch], cwd=repo,
                   check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    try:
        import os
        env = dict(os.environ)
        timestamp = max(int(release.git(repo, 'show', '-s', '--format=%ct', ref)) for ref in (branch, main)) + 1
        env.update(GIT_AUTHOR_DATE=str(timestamp) + ' +0000', GIT_COMMITTER_DATE=str(timestamp) + ' +0000')
        subprocess.run(['git', '-c', 'core.hooksPath=/dev/null', 'merge', '--no-edit', main], cwd=path, check=True,
                       capture_output=True, text=True, env=env)
        yield path, release.git(path, 'rev-parse', 'HEAD')
    finally:
        subprocess.run(['git', 'worktree', 'remove', '--force', str(path)], cwd=repo,
                       check=True, stdout=subprocess.DEVNULL)


def test_candidate(tree, short, log):
    env = dict(__import__('os').environ)
    env.pop('PYTHONPATH', None)
    # 24 Dec 2026 real case: another job held the work browser for 20 min and three layout tests failed the release.
    env['UUTIS_READER_SLOT'] = 'releasetests'
    if short:
        # Discovery retains sibling imports and includes fact/lookup regressions.
        patterns = ('test_*guide*.py', 'test_current_facts.py', 'test_guide_lookups.py',
                    'test_*holiday*.py', 'test_*christmas*.py', 'test_*new_year*.py',
                    'test_*facts*.py', 'test_*lookup*.py', 'test_white_background.py',
                    'test_light_surfaces.py', 'test_no_disclaimers.py', 'test_current_services.py')
        command = [release.PYTHON, '-B', '-c',
                   "import unittest; s=unittest.TestSuite(); l=unittest.TestLoader(); "
                   "[s.addTests(l.discover('tests',pattern=p)) for p in " + repr(patterns) + "]; "
                   "deflat=lambda s: [t for x in s for t in (deflat(x) if isinstance(x,unittest.TestSuite) else [x])]; "
                   "s=unittest.TestSuite({t.id():t for t in deflat(s)}.values()); "
                   "r=unittest.TextTestRunner(verbosity=1).run(s); raise SystemExit(not r.wasSuccessful())"]
    elif (Path(tree) / 'ops/test.py').is_file():
        command = [release.PYTHON, '-B', 'ops/test.py']  # sizes itself to free memory
    else:
        command = [release.PYTHON, '-B', '-m', 'unittest', 'discover', '-s', 'tests']
    with Path(log).open('w') as stream:
        proc = subprocess.run(command, cwd=tree, env=env, stdout=stream, stderr=subprocess.STDOUT,
                              timeout=3600)
    if proc.returncode:
        raise RuntimeError('test suite failed; see ' + str(log))
    return {'lane': 'content' if short else 'full', 'log': str(log), 'sha256': release.sha(log), 'green': True}


try:
    from .health import BUG, POLICY, settling, tick_ok, working_sources
except ImportError:
    from health import BUG, POLICY, settling, tick_ok, working_sources


def watch_tick(root, commit, after, timeout=5400):
    baseline_path = Path(root) / 'health-baselines' / (commit + '.json')
    baseline = json.loads(baseline_path.read_text())['providers'] if baseline_path.exists() else {}
    for path in sorted((Path(root) / 'ticks').glob('*.json')):
        old = json.loads(path.read_text())
        if old.get('finished', 0) < after and old.get('exit_code') == 0:
            for provider, healthy in old.get('result', {}).get('source_health', {}).items():
                baseline.setdefault(provider, healthy)
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        failed = 0
        for path in sorted((Path(root) / 'ticks').glob('*.json')):
            receipt = json.loads(path.read_text())
            if (receipt.get('source_commit') == commit and receipt.get('command') == 'live-tick'
                    and receipt.get('started', 0) >= after):
                if (receipt.get('exit_code') or settling(receipt)) and not receipt.get('code_error') and not failed:
                    failed += 1  # One round can fail on an outside hiccup; the next one decides.
                    continue
                verdict = tick_ok(receipt, baseline=baseline)
                if verdict['decision'] == 'wait':
                    continue
                return dict(receipt, health=verdict)
        time.sleep(5)
    raise RuntimeError('no complete publisher tick from the activated release before deadline')


# Another round or a story mid-publication: waiting is all there is to do.
WAITING = re.compile('Another tick is running|Unresolved publications must be reconciled|'
                     'An earlier site refresh must be reconciled first')
# Nothing reached the site: safe to prepare again under a new identity.
# GitHub or Cloudflare refused the finished upload. Once can be their trouble, twice is ours.
UPLOAD_REFUSED = 'deployment failed; no automatic redispatch'
UNSENT = re.compile('^(SupersededBeforeRemoteCommit|UncommittedPreparationError: .*GitHub )')


def refresh(root, commit, timeout=7200, request=None, patience=1200):
    """Resume the existing refresh checkpoint; never force another remote writer.

    Edge servers, GitHub and in-flight stories cause errors that pass by themselves. Our own
    bugs and policy refusals fail at once; any other error only if it lasts PATIENCE seconds.
    """
    deadline = time.monotonic() + timeout
    failing_since, first_request, renewals, refused = None, request, 0, 0
    while time.monotonic() < deadline:
        command = [release.PYTHON, '-B', str(Path(__file__).with_name('run_released.py')), '--root', str(root)]
        if request:
            command += ['--refresh-request', request]
        try:
            proc = run_group(command + ['site-refresh'], timeout=1700)
        except subprocess.TimeoutExpired:
            continue  # Checkpointed: the next call resumes this same refresh.
        if proc.returncode:
            lines = [line for line in proc.stderr.splitlines() if line.strip()]
            last = lines[-1][:300] if lines else 'no message'
            note_refresh_error(root, commit, last)
            if not WAITING.search(last):
                failing_since = failing_since or time.monotonic()
                refused += UPLOAD_REFUSED in last
                if refused >= 2 or BUG.search(last) or POLICY.search(last) or time.monotonic() - failing_since >= patience:
                    raise RuntimeError('site refresh failed (exit ' + str(proc.returncode) + '): ' + last)
                time.sleep(20)
        else:
            result = json.loads(proc.stdout)  # Progress between errors never resets the patience.
            if (first_request and renewals < 3 and result.get('status') == 'failed'
                    and UNSENT.match(str(result.get('error')))):
                renewals += 1
                request = hashlib.sha256((first_request + ':' + str(renewals)).encode()).hexdigest()
                time.sleep(30)
                continue
            if result.get('status') in ('idle', 'deployed'):
                import sqlite3
                target = (Path(root) / 'current').resolve(strict=True)
                state = Path(json.loads((target / 'config.json').read_text())['state_dir'])
                with sqlite3.connect(f'file:{state / "jobs.sqlite"}?mode=ro', uri=True) as db:
                    row = db.execute('SELECT r.source_commit,q.request FROM site_refreshes r '
                                     'LEFT JOIN site_refresh_requests q ON q.refresh_id=r.id '
                                     'WHERE r.id=? AND r.status="deployed"',
                                     (result.get('site_refresh_id'),)).fetchone()
                if row and row[0] == commit and (request is None or row[1] == request):
                    return result
                time.sleep(1)
                continue  # Finished an older in-flight refresh; now request THIS release.
            if result.get('status') not in ('busy', 'preparation_continues', 'dispatched', 'deploying',
                                            'awaiting_dispatch_visibility', 'dispatch_retry', 'ref_update_retry'):
                raise RuntimeError('site refresh refused: ' + json.dumps(result))
        time.sleep(10)
    raise RuntimeError('site refresh did not complete before deadline')


def reached_site(state, commit):
    """False only when every upload built from COMMIT is confirmed failed: readers never saw it."""
    import sqlite3
    try:
        with sqlite3.connect(f'file:{Path(state) / "jobs.sqlite"}?mode=ro', uri=True) as db:
            return any(db.execute(f"SELECT 1 FROM {table} WHERE source_commit=? AND status!='failed' LIMIT 1",
                                  (commit,)).fetchone() for table in ('site_refreshes', 'publications'))
    except sqlite3.Error:
        return True  # Unsure: put the old pages back.


def activate(root, target, state, expected_fingerprint, repo=None, main_ref=None, expected_main=None,
             config=None, config_sha=None, approved=None, policy_sha=None):
    release.verify(target)
    commit = release.verify(target)['source_commit']
    with release.lock(Path(root) / 'source-writer.lock'):
        # Editor/config fences precede main promotion; repeat under controller lock.
        if expected_main and release.git(repo, 'rev-parse', main_ref + '^{commit}') not in (expected_main, commit):
            raise MainMoved('main moved before switch')
        def fence():
            if config and release.sha(config) != config_sha:
                raise MainMoved('config moved before switch')
            if approved and release.sha(approved) != policy_sha:
                raise MainMoved('approved policy moved before switch')
            if rehearse.fingerprint(state) != expected_fingerprint:
                raise StateMoved('unfinished publisher state moved; run delta rehearsal')
        fence()
        if expected_main:
            ship_source.promote(repo, main_ref, expected_main, commit)
        with release.lock(Path(state) / 'controller.lock'):
            fence()
            release.atomic_json(Path(root) / 'health-baselines' / (commit + '.json'),
                                {'source_commit': commit, 'captured': time.time(),
                                 'providers': working_sources(state)})
            return release.switch(root, target)


class StateMoved(RuntimeError):
    pass


def ship(repo, branch, root, config, *, main_ref='main', policy=None, execute=False,
         max_retries=5, tests=test_candidate, rehearsal=rehearse.rehearse,
         refresh_site=refresh, observe=watch_tick, pages=None, retry=None, wait_timeout=1200, retry_pause=None, reader_accept=None):
    repo, root, config = Path(repo).resolve(), Path(root).resolve(), Path(config).resolve()
    branch_sha = release.git(repo, 'rev-parse', '--verify', branch + '^{commit}')
    config_bytes = config.read_bytes()
    initial_config_sha = hashlib.sha256(config_bytes).hexdigest()
    raw_config = json.loads(config_bytes)
    state = (config.parent / raw_config['state_dir']).resolve()
    standard_policy = config.parent / Path(raw_config.get('policy_file') or state / 'steady-state-policy.json')
    approved = Path(policy).resolve() if policy else standard_policy
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    identity = hashlib.sha256((branch_sha + initial_config_sha + release.sha(approved)).encode()).hexdigest()[:20]
    home = root / 'ships' / identity
    with release.lock(root / 'ship.lock', blocking=False):
        home.mkdir(parents=True, exist_ok=True)
        pointer = home / 'latest.json'
        transaction = Path(json.loads(pointer.read_text())['path']) if pointer.exists() else home
        old_path = transaction / 'ship.json'
        if retry:
            if not retry.strip():
                raise ValueError('--retry requires a non-empty reason')
            if old_path.exists() and json.loads(old_path.read_text())['phase'] not in (
                    'rolled_back', 'rehearsal_failed', 'test_failed', 'failed', 'prepared', 'retry'):
                raise RuntimeError('resume the active attempt before starting --retry')
            transaction = home / 'attempts' / str(time.time_ns())
            transaction.mkdir(parents=True)
            release.atomic_json(pointer, {'path': str(transaction)})
        journal_path = transaction / 'ship.json'
        journal = json.loads(journal_path.read_text()) if journal_path.exists() else {'phase': 'new'}
        def save(phase, **data):
            journal.update(data, phase=phase, branch=branch, branch_sha=branch_sha)
            if retry:
                journal['retry_reason'] = retry
            release.atomic_json(journal_path, journal)
        def require_same_config():
            if release.sha(config) != initial_config_sha:
                save('failed', reason='config changed during preparation; restart ship with the new config')
                raise RuntimeError(journal['reason'])
        def finish_rollback(reason):
            previous, target = Path(journal['previous']), Path(journal['release'])
            save('rolling_back', reason=reason)
            current = (root / 'current').resolve()
            if current == target:
                release.rollback(root, previous)
            elif current != previous:
                save('rollback_required', rollback_code=False)
                raise RuntimeError('another switch prevents automatic rollback')
            save('rolling_back', rollback_code=True)
            with release.lock(root / 'source-writer.lock'):
                reverted = ship_source.undo(repo, root, main_ref, journal.get('rollback_base', journal['main']), journal['commit'])
            save('rolling_back', source_revert=reverted)
            request = hashlib.sha256((str(transaction) + ':rollback').encode()).hexdigest()
            undo = (refresh_site(root, release.verify(previous)['source_commit'], request=request)
                    if reached_site(state, journal['commit']) else {'status': 'no reader page had changed'})
            save('rolled_back', rollback_refresh=undo)
        if journal['phase'] == 'complete':
            return journal
        if journal['phase'] == 'rolling_back':
            finish_rollback(journal.get('reason', 'interrupted rollback'))
            raise RuntimeError('previous failed ship rolled back successfully')
        if journal['phase'] in ('rolled_back', 'rollback_required', 'rehearsal_failed', 'test_failed', 'failed'):
            raise RuntimeError('previous attempt ' + journal['phase'] + '; use --retry REASON; see ' + str(journal_path))
        ship_source.check_refusals(repo, root, main_ref)
        # A crash can land after main fast-forward but before current is switched.
        if journal['phase'] == 'switching' and (root / 'current').resolve() != Path(journal['release']):
            if release.git(repo, 'rev-parse', main_ref) not in (journal['main'], journal['commit']):
                save('retry', reason='main moved during interrupted pre-switch phase')
        if journal['phase'] not in ('switching', 'active', 'refreshed', 'observed'):
            for attempt in range(max_retries):
                require_same_config()
                main = release.git(repo, 'rev-parse', main_ref + '^{commit}')
                current = (root / 'current').resolve() if (root / 'current').exists() else None
                if execute and current is None:
                    raise RuntimeError('seed a verified rollback release before enabling execution')
                base = release.verify(current)['source_commit'] if current else main
                with candidate_tree(repo, branch_sha, main, transaction) as (tree, commit):
                    # Explicit retry after rollback re-applies that refused branch's change.
                    if retry:
                        for path in (root / 'refused').glob('*.json'):
                            refused = json.loads(path.read_text())
                            failed_journals = list(home.glob('ship.json')) + list(home.glob('attempts/*/ship.json'))
                            owns = any(json.loads(p.read_text()).get('commit') == refused['commit'] and
                                       json.loads(p.read_text()).get('branch_sha') == branch_sha for p in failed_journals)
                            if owns and not refused.get('no_change') and refused.get('revert') and ship_source.is_ancestor(tree, refused['revert'], commit):
                                release.git(tree, '-c', 'core.hooksPath=/dev/null', 'revert', '--no-edit', refused['revert'])
                                commit = release.git(tree, 'rev-parse', 'HEAD')
                    short = content_only(repo, base, commit)
                    prepared_result = journal.get('rehearsal') if journal.get('commit') == commit else None
                    save('testing', main=main, rollback_base=base, commit=commit, lane='content' if short else 'full')
                    cache = root / 'test-evidence' / (commit + ('-content.json' if short else '-full.json'))
                    try:
                        if cache.exists():
                            tested = json.loads(cache.read_text())
                        else:
                            tested = tests(tree, short, transaction / 'tests.log')
                            release.atomic_json(cache, tested)
                    except Exception as error:
                        save('test_failed', reason=str(error))
                        raise
                    require_same_config()
                    save('rehearsing', tests=tested)
                    source_policy_sha = release.sha(approved)
                    try:
                        candidate_policy = ship_policy.candidate_policy(tree, base, commit, config, approved,
                                                                        transaction / 'candidate-policy.json')
                        ship_policy.wait_old_policy(state, approved, candidate_policy, timeout=wait_timeout)
                    except Exception as error:
                        save('rehearsal_failed', reason=str(error))
                        raise
                    require_same_config()
                    if (prepared_result and prepared_result.get('ok') and
                            prepared_result.get('config_sha256') == release.sha(config) and
                            prepared_result.get('policy_sha256') == release.sha(candidate_policy)):
                        result = prepared_result
                    else:
                        for snapshot_attempt in range(max_retries):
                            result = rehearsal(tree, commit, config, state=state, policy=candidate_policy,
                                               receipt=transaction / 'rehearsal.json', content_only=short,
                                               **({'reader_accept': reader_accept} if reader_accept else {}))
                            if result.get('ok') or 'changed during capture; retry' not in result.get('reason', ''):
                                break
                    require_same_config()
                    if not result.get('ok') or result.get('historical_chart'):
                        save('rehearsal_failed', reason=result.get('reason', 'invalid rehearsal evidence'))
                        raise RuntimeError('rehearsal failed: ' + journal['reason'])
                    if source_policy_sha != release.sha(approved):
                        save('retry', reason='approved policy moved during verification')
                        continue
                    if main != release.git(repo, 'rev-parse', main_ref + '^{commit}'):
                        save('retry', reason='main moved during verification')
                        continue
                    if result.get('config_sha256') != release.sha(config) or result.get('policy_sha256') != release.sha(candidate_policy):
                        save('retry', reason='config or approved policy moved during verification')
                        continue
                    # State churn repeats ONLY authorize/in-flight/dry tick; full browser
                    # evidence remains bound to this exact commit/config/policy.
                    delta_attempt = 0
                    while True:
                        if rehearse.fingerprint(state) != result['state_fingerprint']:
                            delta_attempt += 1
                            if delta_attempt > max_retries:
                                save('rehearsal_failed', reason='unfinished state kept moving during delta rehearsal')
                                raise RuntimeError(journal['reason'])
                            delta_result = rehearsal(tree, commit, config, state=state, policy=candidate_policy,
                                                     receipt=transaction / ('delta-' + str(delta_attempt) + '.json'),
                                                     content_only=False, delta=True)
                            if not delta_result.get('ok'):
                                save('rehearsal_failed', reason=delta_result.get('reason', 'delta failed'))
                                raise RuntimeError('delta rehearsal failed: ' + journal['reason'])
                            result = dict(result, state_fingerprint=delta_result['state_fingerprint'], delta=delta_result)
                            continue
                        target = release.create(tree, commit, root, config, candidate_policy, result)
                        release.git(repo, 'update-ref', 'refs/release-lane/candidates/' + commit, commit)
                        save('prepared', release=str(target), rehearsal=result, delta_attempts=delta_attempt,
                             approved_policy_sha256=source_policy_sha, candidate_policy=str(candidate_policy))
                        if not execute:
                            return journal
                        save('switching', previous=str(current), activated=time.time())
                        try:
                            activate(root, target, state, result['state_fingerprint'], repo, main_ref, main,
                                     config, result['config_sha256'], approved, source_policy_sha)
                        except StateMoved as error:
                            save('rehearsing', reason=str(error))
                            # Loop performs a delta, with a bound even if state races each activation.
                            result['state_fingerprint'] = None
                            continue
                        except MainMoved as error:
                            save('retry', reason=str(error))
                            break
                        except Exception as error:
                            save('failed', reason=str(error))
                            raise
                        save('active')
                        break
                    if journal['phase'] == 'active':
                        break
            else:
                raise RuntimeError('main kept moving; retry budget exhausted')
        if not execute:
            return journal
        target = Path(journal['release'])
        try:
            if journal['phase'] == 'switching':
                current = (root / 'current').resolve() if (root / 'current').exists() else None
                if current != target:
                    try:
                        activate(root, target, state, journal['rehearsal']['state_fingerprint'],
                                 repo, main_ref, journal['main'], config, journal['rehearsal']['config_sha256'],
                                 approved, journal['approved_policy_sha256'])
                    except (StateMoved, MainMoved):
                        save('retry', reason='pre-switch fence moved; resume verification')
                        raise RuntimeError('pre-switch state moved; resume this attempt')
                save('active')
            if (root / 'current').resolve() != target:
                raise RuntimeError('current changed outside this ship')
            if journal['phase'] == 'active':
                request = hashlib.sha256((str(transaction) + ':ship').encode()).hexdigest()
                save('refreshed', refresh=refresh_site(root, journal['commit'], request=request))
            if journal['phase'] == 'refreshed':
                save('observed', tick=observe(root, journal['commit'], journal['activated']))
            if journal['phase'] == 'observed':
                if pages is None:
                    try:
                        from .browser_check import check_live
                    except ImportError:
                        from browser_check import check_live
                    pages = check_live
                checked = settled_pages(pages, 'https://uutistenlukija.fi', journal['rehearsal']['worker']['pages'],
                                        pause=0 if retry_pause is None else retry_pause)
                approve_released_policy(root, target, standard_policy)
                save('complete', live=checked)
                release.prune(root)
            return journal
        except Exception as error:
            if journal['phase'] == 'retry':
                raise
            previous = journal.get('previous')
            if previous and (root / 'current').resolve() == target:
                try:
                    finish_rollback(str(error))
                except Exception as undo_error:
                    save(journal['phase'], rollback_refresh_error=str(undo_error))
            else:
                save('rollback_required', reason=str(error), rollback_code=False)
            raise


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('branch')
    p.add_argument('--withdraw', nargs=2, metavar=('BEFORE', 'AFTER'),
                   help='take an unreleased edit whose tests failed out of main; the commit is kept under a ref')
    p.add_argument('--repo', type=Path, default=Path(__file__).resolve().parent.parent)
    p.add_argument('--root', type=Path, default=release.DEFAULT_ROOT)
    p.add_argument('--config', type=Path, default=Path('config.json'))
    p.add_argument('--main', default='main')
    p.add_argument('--policy', type=Path)
    p.add_argument('--retry', metavar='REASON')
    p.add_argument('--reader-accept', metavar='REASON',
                   help='release although lesser reader findings are worse than live; look at the pictures first')
    p.add_argument('--wait-timeout', type=float, default=1200)
    p.add_argument('--execute', action='store_true', help='activate, refresh and observe; requires cut-over authorization')
    a = p.parse_args()
    if a.withdraw:
        current = a.root / 'current'
        live = release.verify(current.resolve())['source_commit'] if current.exists() else None
        if live == release.git(a.repo, 'rev-parse', a.withdraw[1]):
            print('NOT WITHDRAWN: that commit is live')
            return 1
        print('WITHDRAWN, main is ' + ship_source.withdraw(a.repo, a.root, a.main, *a.withdraw))
        return 0
    try:
        result = ship(a.repo, a.branch, a.root, a.config, main_ref=a.main,
                      policy=a.policy, execute=a.execute, retry=a.retry, wait_timeout=a.wait_timeout, retry_pause=60,
                      reader_accept=a.reader_accept)
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as error:
        print('SHIP FAILED: ' + str(error))
        return 1
    print(json.dumps({k: result[k] for k in ('phase', 'commit', 'release')}, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
