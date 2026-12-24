#!/usr/bin/env -S -u PYTHONPATH /home/pertt/.hermes/hermes-agent/venv/bin/python -B
"""Run every unittest file in isolated, memory-bounded Python processes."""
from __future__ import annotations

import argparse
import concurrent.futures
import hashlib
import json
import os
from pathlib import Path
import random
import signal
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
MIB = 1024 * 1024
RESERVE_MIB = 512
WORKER_MIB = 384
MAX_WORKERS = 3  # Measured RSS fits 2 GiB; leave one of four cores for the publisher.


def source_fingerprint(root=ROOT):
    files = subprocess.check_output(
        ['git', 'ls-files', '--cached', '--others', '--exclude-standard', '-z'], cwd=root)
    head = subprocess.run(['git', 'rev-parse', '--verify', 'HEAD'], cwd=root,
                          capture_output=True, check=False).stdout
    result = hashlib.sha256(head)
    for name in sorted(set(files.split(b'\0')) - {b''}):
        result.update(name + b'\0')
        path = root / os.fsdecode(name)
        if not path.is_file():
            result.update(b'missing\0')
            continue
        with path.open('rb') as stream:
            for block in iter(lambda: stream.read(128 * 1024), b''):
                result.update(block)
    return result.hexdigest()


def available_mib():
    info = dict(line.split(':', 1) for line in Path('/proc/meminfo').read_text().splitlines())
    available = int(info['MemAvailable'].split()[0]) // 1024
    # Respect both cgroup layouts, as well as host availability.
    for limit_path, used_path in (
        ('/sys/fs/cgroup/memory.max', '/sys/fs/cgroup/memory.current'),
        ('/sys/fs/cgroup/memory/memory.limit_in_bytes', '/sys/fs/cgroup/memory/memory.usage_in_bytes'),
    ):
        try:
            limit, used = Path(limit_path).read_text().strip(), int(Path(used_path).read_text())
            if limit != 'max':
                available = min(available, max(0, (int(limit) - used) // MIB))
        except FileNotFoundError:
            pass
    return available


def worker_count(available, cpus, requested=None):
    capacity = min(MAX_WORKERS, max(1, cpus - 1), max(0, (available - RESERVE_MIB) // WORKER_MIB))
    if capacity < 1:
        raise ValueError(f'need at least {RESERVE_MIB + WORKER_MIB} MiB available; found {available} MiB')
    if requested is not None and not 1 <= requested <= capacity:
        raise ValueError(f'{requested} workers exceed safe capacity {capacity} ({available} MiB available)')
    return requested or capacity


def file_order(paths, timings, shuffle=None):
    ordered = sorted(paths, key=lambda p: (-timings.get(p.name, {}).get('seconds', 0), p.name))
    if shuffle is not None:
        random.Random(shuffle).shuffle(ordered)
    return ordered


def worker_environment(work, offset_days):
    env = os.environ.copy()
    for name in list(env):
        if (name.startswith(('CF_', 'CLOUDFLARE_', 'AWS_', 'OPENAI_', 'ANTHROPIC_', 'CODEX_'))
                or name in {'PYTHONPATH', 'PYTHONHOME', 'GH_TOKEN', 'GITHUB_TOKEN'}):
            env.pop(name)
    env.update(HOME=str(work), XDG_CONFIG_HOME=str(work / 'config'),
               XDG_DATA_HOME=str(work / 'data'), XDG_CACHE_HOME=str(work / 'cache'),
               TMPDIR=str(work), PYTHONDONTWRITEBYTECODE='1', MALLOC_ARENA_MAX='1',
               PYTHONPATH=os.pathsep.join((str(ROOT / 'ops/test_runtime'), str(ROOT / 'tests/runtime'), str(ROOT), str(ROOT / 'tests'))),
               UUT_TEST_RUNTIME='1', UUT_TEST_CLOCK_DAYS=str(offset_days),
               UUTIS_READER_SLOT_SECONDS='120')
    # Node versions reserve very different amounts of ADDRESS space at start (real use is
    # bounded by the heap flag below). A launcher lifts the soft limit for node alone, so
    # the result does not depend on whose PATH started the suite.
    import shutil
    launcher = str(ROOT / 'tests/runtime/bin')
    paths = [p for p in env.get('PATH', os.defpath).split(os.pathsep) if p != launcher]
    env['UUT_TEST_NODE'] = shutil.which('node', path=os.pathsep.join(paths)) or ''
    env['PATH'] = os.pathsep.join([launcher] + paths)
    # These DOM/contract checks do not need a JIT. Bound V8's heap and avoid its
    # large compiler-zone reservations under the inherited address-space limit.
    env['NODE_OPTIONS'] = '--jitless --max-old-space-size=96 --require=' + str(ROOT / 'tests/runtime/clock.cjs')
    return env


def limit_memory(resource):
    # Soft limit only: Python stays bounded while the node launcher may lift it.
    resource.setrlimit(resource.RLIMIT_AS, (WORKER_MIB * MIB, resource.getrlimit(resource.RLIMIT_AS)[1]))


def initialize_worker(scratch):
    import resource
    import threading
    os.setsid()
    limit_memory(resource)
    threading.stack_size(512 * 1024)
    sys.path[:0] = [str(ROOT / 'tests'), str(ROOT)]
    directory = Path(scratch) / str(os.getpid())
    directory.mkdir()
    (directory / 'pid').write_text(str(os.getpid()))


def pooled_file(path, scratch):
    import contextlib
    import io
    worker = Path(scratch) / str(os.getpid())
    status = worker / 'status.json'
    status.write_text(json.dumps({'file': path.name, 'started': time.monotonic()}))
    started = time.monotonic()
    with tempfile.TemporaryDirectory(prefix='file-', dir=worker) as temporary:
        work = Path(temporary)
        old_env = os.environ.copy()
        os.environ.update(worker_environment(work, int(old_env.get('UUT_TEST_CLOCK_DAYS', '0'))))
        tempfile.tempdir = str(work)
        log = io.StringIO()
        try:
            with contextlib.redirect_stdout(log), contextlib.redirect_stderr(log):
                child(path, work / 'result.json')
            result = json.loads((work / 'result.json').read_text())
        finally:
            os.environ.clear()
            os.environ.update(old_env)
            tempfile.tempdir = old_env.get('TMPDIR')
            status.unlink(missing_ok=True)
        result.update(seconds=time.monotonic() - started, log=log.getvalue())
        return result


def stop_auxiliary_groups(scratch):
    for file in Path(scratch).rglob('.uut-test-process-group'):
        try:
            pid = int(file.read_text())
            if pid > 1 and pid != os.getpgrp():
                os.killpg(pid, signal.SIGKILL)
        except (OSError, ValueError):
            pass


def stop_workers(scratch):
    stop_auxiliary_groups(scratch)
    for file in Path(scratch).glob('*/pid'):
        try:
            os.killpg(int(file.read_text()), signal.SIGKILL)
        except ProcessLookupError:
            pass


def run_file(path, offset_days, cancelled):
    """One fresh interpreter per file, with its own HOME and temporary files."""
    scratch = ROOT / '.test-results/tmp'
    scratch.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='worker-', dir=scratch) as temporary:
        work = Path(temporary)
        result_path = work / 'result.json'
        env = worker_environment(work, offset_days)
        command = [sys.executable, '-B', str(ROOT / 'ops/test.py'), '--_file', str(path),
                   '--_result', str(result_path)]
        started = time.monotonic()
        # A file is a process group so cancellation also stops its CLI children.
        with (work / 'output.log').open('w+') as output:
            process = subprocess.Popen(command, cwd=ROOT, env=env, stdout=output, stderr=output,
                                       start_new_session=True)
            failure = None
            try:
                while process.poll() is None:
                    if cancelled.is_set():
                        failure = 'cancelled after resource failure'
                        break
                    if available_mib() < RESERVE_MIB:
                        cancelled.set()
                        failure = f'memory pressure: less than {RESERVE_MIB} MiB available; stopped before swapping'
                        break
                    if time.monotonic() - started > 180:
                        failure = 'file exceeded 180 second timeout'
                        break
                    time.sleep(.1)
            finally:
                if process.poll() is None:
                    os.killpg(process.pid, signal.SIGKILL)
                process.wait()
                stop_auxiliary_groups(work)
            output.seek(0)
            log = output.read()
        try:
            result = json.loads(result_path.read_text())
        except (OSError, ValueError):
            result = {'tests': 0, 'failures': [path.stem + ': worker exited without a result']}
        if failure or process.returncode not in (0, 1):
            result['failures'].append(path.stem + ': ' + (failure or f'worker exit {process.returncode}'))
        if process.returncode and not result['failures']:
            result['failures'].append(path.stem + ': inconsistent worker exit')
        result.update(seconds=time.monotonic() - started, log=log)
        return result


def child(path, output):
    import resource
    import unittest
    # Includes descendants; catches runaway allocations without using swap.
    limit_memory(resource)
    sys.path[:0] = [str(ROOT / 'tests'), str(ROOT)]
    suite = unittest.defaultTestLoader.discover(str(path.parent), pattern=path.name)
    result = unittest.TextTestRunner(verbosity=1).run(suite)
    data = {'tests': result.testsRun,
            'failures': [test.id() for test, _ in result.failures + result.errors],
            'skipped': [(test.id(), why) for test, why in result.skipped],
            'peak_rss_mib': resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024}
    data['failures'] += [test.id() + ': unexpected success' for test in result.unexpectedSuccesses]
    data['failures'] += [test.id() + ': skipped: ' + why for test, why in result.skipped]
    data['failures'] += [test.id() + ': expected failure' for test, _ in result.expectedFailures]
    if not result.testsRun:
        data['failures'].append(path.stem + ': no tests discovered')
    output.write_text(json.dumps(data))
    return 0 if not data['failures'] else 1


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--workers', type=int, help='lower the safe default (at most three)')
    parser.add_argument('--shuffle', type=int, metavar='SEED', help='shuffle file order reproducibly')
    parser.add_argument('--clock-offset-days', type=int, default=0, help='shift wall clocks in all Python children')
    parser.add_argument('--profile', type=Path, default=ROOT / '.test-results/timings.json')
    parser.add_argument('--_file', type=Path, help=argparse.SUPPRESS)
    parser.add_argument('--_result', type=Path, help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    if args._file:
        return child(args._file, args._result)
    started = time.monotonic()
    try:
        source_before = source_fingerprint()
        memory = available_mib()
        cpus = len(os.sched_getaffinity(0)) if hasattr(os, 'sched_getaffinity') else os.cpu_count() or 1
        workers = worker_count(memory, cpus, args.workers)
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        print(f'RED resource check: {error}', flush=True)
        return 1
    try:
        previous = json.loads(args.profile.read_text())
    except (OSError, ValueError):
        previous = {}
    paths = file_order(list((ROOT / 'tests').glob('test*.py')), previous, args.shuffle)
    print(f'{len(paths)} files; {workers} workers; {memory} MiB available; '
          f'{WORKER_MIB} MiB/worker + {RESERVE_MIB} MiB reserve; '
          f'clock {args.clock_offset_days:+d} days; shuffle {args.shuffle}', flush=True)
    import multiprocessing
    import shutil
    if shutil.which('node') is None:
        print('RED Node is required for the offline reader/client tests', flush=True)
        return 1
    outcomes = {}
    scratch_parent = ROOT / '.test-results/tmp'
    scratch_parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='suite-', dir=scratch_parent) as temporary:
        scratch = Path(temporary)
        old_env = os.environ.copy()
        worker_env = worker_environment(scratch, args.clock_offset_days)
        os.environ.clear()
        os.environ.update(worker_env)
        pool = concurrent.futures.ProcessPoolExecutor(
            max_workers=workers, mp_context=multiprocessing.get_context('spawn'),
            initializer=initialize_worker, initargs=(str(scratch),))
        try:
            futures = {pool.submit(pooled_file, path, str(scratch)): path for path in paths}
            pending = set(futures)
            resource_failure = None
            while pending:
                done, pending = concurrent.futures.wait(
                    pending, timeout=.1, return_when=concurrent.futures.FIRST_COMPLETED)
                if resource_failure is None:
                    if available_mib() < RESERVE_MIB:
                        resource_failure = f'memory pressure: less than {RESERVE_MIB} MiB available'
                    for status in scratch.glob('*/status.json'):
                        try:
                            active = json.loads(status.read_text())
                            if time.monotonic() - active['started'] > 180:
                                resource_failure = active['file'] + ': file exceeded 180 second timeout'
                        except (OSError, ValueError):
                            pass  # The worker may finish while this snapshot is read.
                    if resource_failure:
                        stop_workers(scratch)
                for future in done:
                    path = futures[future]
                    try:
                        result = future.result()
                    except Exception as error:
                        result = {'tests': 0, 'seconds': 0,
                                  'failures': [path.stem + ': ' + (resource_failure or str(error))], 'log': ''}
                    outcomes[path.name] = {k: v for k, v in result.items() if k != 'log'}
                    if result['failures']:
                        print(result['log'], end='', flush=True)
                    print(f'{"FAIL" if result["failures"] else "PASS"} {path.name} '
                          f'{result["tests"]} tests {result["seconds"]:.2f}s', flush=True)
        except KeyboardInterrupt:
            stop_workers(scratch)
            print('RED interrupted', flush=True)
            return 1
        finally:
            pool.shutdown(wait=True, cancel_futures=True)
            os.environ.clear()
            os.environ.update(old_env)
    source_after = source_fingerprint()
    args.profile.parent.mkdir(parents=True, exist_ok=True)
    args.profile.write_text(json.dumps(outcomes, indent=2, sort_keys=True) + '\n')
    failures = [name for result in outcomes.values() for name in result['failures']]
    if source_after != source_before:
        failures.append('source changed during run; rerun against the final checkout')
    count = sum(result['tests'] for result in outcomes.values())
    if failures:
        print('RED ' + '; '.join(failures), flush=True)
        return 1
    print(f'GREEN {count} tests, {time.monotonic() - started:.2f} seconds', flush=True)
    return 0


if __name__ == '__main__':
    sys.exit(main())
