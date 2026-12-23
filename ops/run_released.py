#!/usr/bin/env python3
"""Stable systemd entry point. Resolve current ONCE and hold its lease until exit."""
import argparse
import fcntl
import json
import os
from pathlib import Path
import subprocess
import sys
import time

try:
    from .health import stored_code_error
    from .release import DEFAULT_ROOT, PYTHON, atomic_json, verify, lock
except ImportError:
    from health import stored_code_error
    from release import DEFAULT_ROOT, PYTHON, atomic_json, verify, lock


def run(root, command='live-tick', refresh_request=None):
    root = Path(root).resolve()
    # Lease acquisition and current resolution serialize with prune/switch.
    with lock(root / 'release.lock'):
        target = (root / 'current').resolve(strict=True)
        (root / 'leases').mkdir(exist_ok=True)
        lease = (root / 'leases' / target.name).open('a')
        fcntl.flock(lease, fcntl.LOCK_SH)
    observation = None
    try:
        manifest = verify(target)
        env = {k: v for k, v in os.environ.items() if k not in ('PYTHONPATH', 'PYTHONHOME')}
        env.pop('UUTIS_REFRESH_REQUEST', None)
        if refresh_request:
            env['UUTIS_REFRESH_REQUEST'] = refresh_request
        observations = root / 'observations'
        observations.mkdir(mode=0o700, exist_ok=True)
        observation = observations / (str(os.getpid()) + '-' + str(time.time_ns()) + '.json')
        env['UUTIS_SOURCE_HEALTH_RECEIPT'] = str(observation)
        started = time.time()
        proc = subprocess.run([PYTHON, '-B', '-m', 'news_mvp', command,
                               '--config', str(target / 'config.json')],
                              cwd=target, env=env, stdout=subprocess.PIPE)
        # stdout is the publisher's structured result; malformed output is failure.
        try:
            result = json.loads(proc.stdout)
            if not isinstance(result, dict):
                result = {'status': 'invalid_tick_output'}
        except ValueError:
            result = {'status': 'invalid_tick_output'}
        state = json.loads((target / 'config.json').read_text())['state_dir']
        code_error = stored_code_error(state, result)
        if observation.exists():
            try:
                health = json.loads(observation.read_text())
                if not isinstance(health, dict) or any(type(v) is not bool for v in health.values()):
                    raise ValueError('invalid source health')
                result = dict(result, source_health=health)
            except (OSError, ValueError):
                code_error = code_error or 'invalid_source_health'

        receipt = {'release': str(target), 'source_commit': manifest['source_commit'],
                   'started': started, 'finished': time.time(), 'exit_code': proc.returncode,
                   'command': command, 'result': result, 'code_error': code_error}
        atomic_json(root / 'ticks' / (str(time.time_ns()) + '.json'), receipt)
        # Inherit stderr unchanged; preserve stdout bytes, whitespace and line breaks.
        # No diagnostics are copied to the receipt or reformatted for the journal.
        if isinstance(proc.stdout, bytes):
            sys.stdout.buffer.write(proc.stdout)
            sys.stdout.buffer.flush()
        else:  # file-like streams used by embedders/tests
            sys.stdout.write(proc.stdout)
            sys.stdout.flush()
        return proc.returncode or (1 if code_error or result.get('status') == 'invalid_tick_output' else 0)
    finally:
        if observation is not None:
            observation.unlink(missing_ok=True)
            observation.with_name(observation.name + ".tmp").unlink(missing_ok=True)
        lease.close()


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--root', type=Path, default=DEFAULT_ROOT)
    p.add_argument('--refresh-request', help='idempotent SHA256 ship/rollback request identity')
    p.add_argument('command', choices=('live-tick', 'site-refresh'), nargs='?', default='live-tick')
    a = p.parse_args()
    raise SystemExit(run(a.root, a.command, a.refresh_request))
