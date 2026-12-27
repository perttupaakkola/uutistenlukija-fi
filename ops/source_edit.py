#!/usr/bin/env python3
"""Proposed replacement for the engine's source guard after release cut-over.

Serialize source edits ONLY. A failed edit is saved as a patch and the folder is cleaned,
so the next unattended job is not blocked; immutable current keeps serving news. This guard never approves policy or publishes.
"""
import argparse
import os
from pathlib import Path
import signal
import subprocess

try:
    from .release import DEFAULT_ROOT, git, lock
except ImportError:
    from release import DEFAULT_ROOT, git, lock


def clean(repo, root, before):
    """Folder was clean at BEFORE, so everything since belongs to the failed command."""
    import time
    git(repo, 'add', '-A')
    patch = subprocess.check_output(['git', 'diff', '--cached', '--binary', before], cwd=repo)
    if patch:
        folder = Path(root) / 'failed-edits'
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        (folder / (str(time.time_ns()) + '.patch')).write_bytes(patch)
        for old in sorted(folder.glob('*.patch'))[:-20]:
            old.unlink()
    # 28 Dec 2026: a cherry-pick of several commits that stopped on a conflict left its to-do list behind,
    # and every later release failed with "cherry-pick is already in progress". The reset does not clear it.
    git(repo, 'cherry-pick', '--quit')
    git(repo, 'reset', '-q', '--hard', before)


def edit(repo, command, root=DEFAULT_ROOT, timeout=600):
    repo = Path(repo).resolve(strict=True)
    if not command or not 1 <= timeout <= 600:
        raise ValueError('One edit command and timeout in 1..600 seconds required')
    if any(token in ' '.join(command) for token in ('live-tick', 'site-refresh', 'workflow run', 'git push')):
        raise ValueError('Use ops/ship.py for releases')
    with lock(Path(root) / 'source-writer.lock'):
        if git(repo, 'status', '--porcelain').strip():
            raise RuntimeError('Source is dirty; reconcile it before another guarded edit')
        before = git(repo, 'rev-parse', 'HEAD')
        proc = subprocess.Popen(command, cwd=repo, start_new_session=True)
        try:
            code = proc.wait(timeout=timeout)
        except BaseException:
            os.killpg(proc.pid, signal.SIGTERM)
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                os.killpg(proc.pid, signal.SIGKILL); proc.wait()
            clean(repo, root, before)
            raise
        if code:
            clean(repo, root, before)
            raise RuntimeError('Edit command failed; its changes were saved under failed-edits; current is unaffected')
        after = git(repo, 'rev-parse', 'HEAD')
        if git(repo, 'status', '--porcelain').strip() or before == after:
            clean(repo, root, before)
            raise RuntimeError('Edit must finish in a clean new commit; current release is unaffected')
        return after


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--repo',type=Path,default=Path.cwd())
    p.add_argument('--root',type=Path,default=DEFAULT_ROOT)
    p.add_argument('--timeout',type=int,default=600)
    p.add_argument('command',nargs=argparse.REMAINDER)
    a=p.parse_args()
    command=a.command[1:] if a.command[:1]==['--'] else a.command
    print(edit(a.repo,command,a.root,a.timeout))


if __name__ == '__main__':
    main()
