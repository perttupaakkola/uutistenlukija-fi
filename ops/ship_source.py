"""Source-main promotion and additive rollback. All callers hold source-writer.lock."""
import os
from pathlib import Path
import subprocess
import tempfile

try:
    from . import release
except ImportError:
    import release


def is_ancestor(repo, before, after):
    return subprocess.run(['git', 'merge-base', '--is-ancestor', before, after], cwd=repo,
                          stdout=subprocess.DEVNULL, stderr=subprocess.PIPE).returncode == 0


def main_checkout(repo, main_ref):
    for record in release.git(repo, 'worktree', 'list', '--porcelain').split('\n\n'):
        fields = dict(line.split(' ', 1) for line in record.splitlines() if ' ' in line)
        if fields.get('branch') == 'refs/heads/' + main_ref:
            return Path(fields['worktree'])
    return None


def promote(repo, main_ref, expected, commit):
    current = release.git(repo, 'rev-parse', main_ref + '^{commit}')
    if current not in (expected, commit):
        raise RuntimeError('main moved before source promotion')
    if not is_ancestor(repo, current, commit):
        raise RuntimeError('refusing non-fast-forward source main update')
    checkout = main_checkout(repo, main_ref)
    if checkout:
        if release.git(checkout, 'status', '--porcelain'):
            raise RuntimeError('main checkout is dirty: ' + str(checkout) + '; commit or reconcile edits before shipping')
        release.git(checkout, '-c', 'core.hooksPath=/dev/null', 'merge', '--ff-only', commit)
    else:
        release.git(repo, 'update-ref', 'refs/heads/' + main_ref, commit, current)


def undo(repo, root, main_ref, base, commit):
    """Reverse exactly the released diff atop latest main; never reset later work."""
    marker = Path(root) / 'refused' / (commit + '.json')
    if marker.exists():
        data = __import__('json').loads(marker.read_text())
        if data.get('revert') and is_ancestor(repo, data['revert'], main_ref):
            return data['revert']
    release.atomic_json(marker, {'base': base, 'commit': commit, 'reason': 'failed release; rollback pending'})
    head = release.git(repo, 'rev-parse', main_ref)
    # Already absent (for example another operator reverted it): never apply to unrelated history.
    if not is_ancestor(repo, commit, head):
        raise RuntimeError('refused release is not in current main; reconcile refusal marker')
    patch = subprocess.check_output(['git', 'diff', '--binary', base, commit], cwd=repo)
    with tempfile.TemporaryDirectory(prefix='uutis-revert-') as parent:
        tree = Path(parent) / 'tree'
        release.git(repo, '-c', 'core.hooksPath=/dev/null', 'worktree', 'add', '--detach', str(tree), head)
        try:
            if patch:
                proc = subprocess.run(['git', 'apply', '--reverse', '--index', '--3way'], cwd=tree,
                                      input=patch, capture_output=True)
                if proc.returncode:
                    raise RuntimeError('rollback source revert conflicts with later work; refused marker blocks shipping')
                release.git(tree, '-c', 'core.hooksPath=/dev/null', 'commit', '-qm',
                            'Revert refused release ' + commit)
            reverted = release.git(tree, 'rev-parse', 'HEAD')
            # Persist identity before promotion so interruption can resume safely.
            release.git(repo, 'update-ref', 'refs/release-lane/reverts/' + commit, reverted)
            release.atomic_json(marker, {'base': base, 'commit': commit, 'revert': reverted, 'no_change': not bool(patch)})
            promote(repo, main_ref, head, reverted)
            return reverted
        finally:
            release.git(repo, 'worktree', 'remove', '--force', str(tree))


def withdraw(repo, root, main_ref, before, after):
    """An edit that failed its tests or rehearsal must not sit in main and fail everyone's next release."""
    before, after = release.git(repo, 'rev-parse', before), release.git(repo, 'rev-parse', after)
    with release.lock(Path(root) / 'source-writer.lock'):
        release.git(repo, 'update-ref', 'refs/release-lane/withdrawn/' + after, after)
        head = release.git(repo, 'rev-parse', main_ref)
        if not is_ancestor(repo, after, head):
            return head  # Already gone.
        checkout = main_checkout(repo, main_ref)
        if head == after and checkout and not release.git(checkout, 'status', '--porcelain'):
            release.git(checkout, '-c', 'core.hooksPath=/dev/null', 'reset', '-q', '--hard', before)
            return before
        return undo(repo, root, main_ref, before, after)


def check_refusals(repo, root, main_ref):
    import json
    for path in (Path(root) / 'refused').glob('*.json'):
        data = json.loads(path.read_text())
        if not data.get('revert') or not is_ancestor(repo, data['revert'], main_ref):
            raise RuntimeError('unresolved refused release blocks shipping: ' + str(path))
