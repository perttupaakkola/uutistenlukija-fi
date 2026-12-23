#!/usr/bin/env python3
"""Immutable, exact-commit publisher releases. This command never publishes a site."""
import argparse
from contextlib import contextmanager
import fcntl
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tarfile
import tempfile
import time

PYTHON = '/home/pertt/.hermes/hermes-agent/venv/bin/python'
DEFAULT_ROOT = Path('/home/pertt/.local/share/uutistenlukija-releases')


def git(repo, *args):
    return subprocess.check_output(['git', *args], cwd=repo, text=True).strip()


def sha(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest()


def atomic_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix='.' + path.name, dir=path.parent)
    try:
        with os.fdopen(fd, 'w') as handle:
            json.dump(value, handle, indent=2, sort_keys=True)
            handle.write('\n')
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
        sync_directory(path.parent)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def sync_directory(path):
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


@contextmanager
def lock(path, blocking=True):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('a') as handle:
        fcntl.flock(handle, fcntl.LOCK_EX | (0 if blocking else fcntl.LOCK_NB))
        yield


def archive(repo, commit, destination):
    """Reject links and non-regular members; no archive path can escape staging."""
    destination = Path(destination)
    destination.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryFile() as stream:
        subprocess.run(['git', 'archive', '--format=tar', commit], cwd=repo,
                       stdout=stream, check=True)
        stream.seek(0)
        with tarfile.open(fileobj=stream) as bundle:
            for member in bundle:
                path = destination / member.name
                if (not path.resolve().is_relative_to(destination.resolve()) or
                        not (member.isdir() or member.isfile())):
                    raise ValueError('Unsafe release archive member: ' + member.name)
                bundle.extract(member, destination, filter='data')


def thaw_remove(path):
    path = Path(path)
    if not path.exists():
        return
    for folder, dirs, files in os.walk(path):
        os.chmod(folder, 0o700)
        for name in files:
            os.chmod(Path(folder) / name, 0o600)
    shutil.rmtree(path)


def verify(path):
    path = Path(path).resolve(strict=True)
    manifest = json.loads((path / '.release.json').read_text())
    if any(p.is_symlink() for p in path.rglob('*')):
        raise ValueError('Release contains a substituted link')
    actual = {str(p.relative_to(path)) for p in path.rglob('*') if p.is_file()}
    if actual != set(manifest['files']) | {'.release.json'}:
        raise ValueError('Release file set changed')
    for name, expected in manifest['files'].items():
        file = path / name
        if file.is_symlink() or not file.resolve().is_relative_to(path) or sha(file) != expected:
            raise ValueError('Release bytes changed: ' + name)
    return manifest


def create(repo, commit, root, config, policy=None, evidence=None):
    repo, root, config = Path(repo).resolve(), Path(root).resolve(), Path(config).resolve()
    commit = git(repo, 'rev-parse', '--verify', commit + '^{commit}')
    config_bytes = config.read_bytes()
    raw = json.loads(config_bytes)
    # Relative runtime state/output paths must retain their original meaning.
    for key in ('state_dir', 'output_dir'):
        raw[key] = str((config.parent / raw[key]).resolve())
    if policy is None:
        policy = config.parent / Path(raw.get('policy_file') or Path(raw['state_dir']) / 'steady-state-policy.json')
    policy_bytes = Path(policy).read_bytes()
    if evidence is not None and (
            evidence.get('ok') is not True or evidence.get('historical_chart') or
            evidence.get('commit') != commit or
            evidence.get('config_sha256') != hashlib.sha256(config_bytes).hexdigest() or
            evidence.get('policy_sha256') != hashlib.sha256(policy_bytes).hexdigest()):
        raise ValueError('Rehearsal evidence does not bind this commit, config and policy')
    identity = hashlib.sha256(json.dumps(raw, sort_keys=True).encode() + policy_bytes).hexdigest()[:16]
    name = commit + '-' + identity
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    with lock(root / 'release.lock'):
        target = root / 'releases' / name
        if target.exists():
            verify(target)
            return target
        target.parent.mkdir(exist_ok=True)
        staging = Path(tempfile.mkdtemp(prefix='.release-', dir=target.parent))
        try:
            archive(repo, commit, staging)
            raw['policy_file'] = str(target / 'approved-policy.json')
            (staging / 'config.json').write_text(json.dumps(raw, indent=2) + '\n')
            (staging / 'approved-policy.json').write_bytes(policy_bytes)
            files = {str(p.relative_to(staging)): sha(p) for p in staging.rglob('*') if p.is_file()}
            tracked = git(repo, 'ls-tree', '-r', '--name-only', commit).splitlines()
            atomic_json(staging / '.release.json', {
                'schema': 1, 'source_commit': commit, 'created': time.time(),
                'files': files, 'tracked_files': tracked, 'evidence': evidence,
            })
            target.parent.mkdir(exist_ok=True)
            for p in staging.rglob('*'):
                if p.is_file():
                    with p.open('rb') as handle:
                        os.fsync(handle.fileno())
                    os.chmod(p, 0o555 if os.access(p, os.X_OK) else 0o444)
            for folder, _, _ in os.walk(staging, topdown=False):
                sync_directory(folder)
                os.chmod(folder, 0o555)
            os.rename(staging, target)
            sync_directory(target.parent)
            return target
        finally:
            if staging.exists():
                thaw_remove(staging)


def _link(root, name, target):
    temporary = root / ('.' + name + '-' + str(os.getpid()))
    try:
        temporary.symlink_to(os.path.relpath(target, root))
        os.replace(temporary, root / name)
        sync_directory(root)
    finally:
        temporary.unlink(missing_ok=True)


def switch(root, target):
    root, target = Path(root).resolve(), Path(target).resolve(strict=True)
    if target.parent != root / 'releases':
        raise ValueError('Release is outside this release root')
    with lock(root / 'release.lock'):
        verify(target)
        previous = _switch_locked(root, target)
    prune(root)
    return previous


def _switch_locked(root, target):
    current = (root / 'current').resolve() if (root / 'current').exists() else None
    if current == target:
        return current
    if current:
        _link(root, 'previous', current)
    _link(root, 'current', target)
    return current


def rollback(root, target=None):
    root = Path(root).resolve()
    with lock(root / 'release.lock'):
        if target is None:
            target = (root / 'previous').resolve(strict=True)
        target = Path(target).resolve(strict=True)
        if target.parent != root / 'releases':
            raise ValueError('Rollback target is outside this release root')
        verify(target)
        _switch_locked(root, target)
    prune(root)
    return Path(target)


def prune(root, keep=3):
    """Running ticks hold a shared lease. Never unlink code they may import later."""
    root = Path(root).resolve()
    with lock(root / 'release.lock'):
        pinned = {(root / n).resolve() for n in ('current', 'previous') if (root / n).exists()}
        paths = list((root / 'releases').iterdir())
        for path in paths:
            if path.name.startswith('.release-'):
                thaw_remove(path)
        releases = sorted((p for p in paths if not p.name.startswith('.release-')),
                          key=lambda p: p.stat().st_mtime, reverse=True)
        retained = set(releases[:keep]) | pinned
        for path in releases:
            if path in retained:
                continue
            try:
                with lock(root / 'leases' / path.name, blocking=False):
                    thaw_remove(path)
            except BlockingIOError:
                pass  # The next prune removes it after the tick exits.


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--root', type=Path, default=DEFAULT_ROOT)
    p.add_argument('--repo', type=Path, default=Path(__file__).resolve().parent.parent)
    sub = p.add_subparsers(dest='command', required=True)
    c = sub.add_parser('create')
    c.add_argument('commit')
    c.add_argument('--config', type=Path, required=True)
    c.add_argument('--policy', type=Path)
    c.add_argument('--evidence', type=Path, required=True, help='successful exact-commit rehearsal receipt')
    s = sub.add_parser('switch'); s.add_argument('release', type=Path)
    sub.add_parser('rollback'); sub.add_parser('prune')
    a = p.parse_args()
    if a.command == 'create':
        evidence = json.loads(a.evidence.read_text())
        commit = git(a.repo, 'rev-parse', a.commit + '^{commit}')
        raw = json.loads(a.config.read_text())
        policy = a.policy or a.config.parent / Path(raw.get('policy_file') or
                                                   Path(raw['state_dir']) / 'steady-state-policy.json')
        if (evidence.get('ok') is not True or evidence.get('commit') != commit or
                evidence.get('historical_chart') or evidence.get('config_sha256') != sha(a.config) or
                evidence.get('policy_sha256') != sha(policy)):
            p.error('Successful rehearsal of this exact commit is required')
        print(create(a.repo, commit, a.root, a.config, a.policy, evidence))
    elif a.command == 'switch':
        switch(a.root, a.release)
    elif a.command == 'rollback':
        print(rollback(a.root))
    else:
        prune(a.root)


if __name__ == '__main__':
    main()
