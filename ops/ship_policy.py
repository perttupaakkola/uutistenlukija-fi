"""Derive only the source guard's known reviewed digest changes, into the release."""
import json
import os
from pathlib import Path
import subprocess
import tempfile

try:
    from . import release, rehearse
except ImportError:
    import release, rehearse

DIGEST_KEYS = ('source_policy_sha256', 'text_only_policy_sha256', 'earnings_policy_sha256',
               'weekly_economy_policy_sha256', 'explainer_policy_sha256')


def derive(old, probe, touched):
    if probe.get('ok'):
        return old
    diff = probe.get('diff') or []
    if not diff or not set(diff) <= set(DIGEST_KEYS) or not any(p.startswith('reviews/') for p in touched):
        raise RuntimeError('policy refused: only known digests with a reviews/ record may change; differs: '
                           + ','.join(diff) + '; ' + probe.get('error', ''))
    return dict(old, **{k: probe['expected'][k] for k in diff})


def candidate_policy(tree, before, commit, config, approved, output):
    # Tiny synthetic repositories in boundary tests have no authorization module.
    if not (Path(tree) / 'news_mvp/authorization.py').is_file():
        return Path(approved)
    with tempfile.TemporaryDirectory(prefix='uutis-policy-') as scratch:
        env = {k: v for k, v in os.environ.items() if k not in ('PYTHONPATH', 'PYTHONHOME')}
        proc = subprocess.run([release.PYTHON, '-B', str(Path(__file__).with_name('policy_probe.py')),
                               str(tree), str(config), str(approved), scratch],
                              cwd=tree, env=env, capture_output=True, text=True, timeout=120)
        if proc.returncode:
            raise RuntimeError('candidate policy probe failed: ' + proc.stderr[-500:])
        probe = json.loads(proc.stdout)
    old = json.loads(Path(approved).read_text())
    touched = release.git(tree, 'diff', '--name-only', before, commit).splitlines()
    policy = derive(old, probe, touched)
    if policy == old:
        return Path(approved)
    release.atomic_json(output, policy)
    return Path(output)


def wait_old_policy(state, approved, candidate, timeout=1200):
    if Path(approved).read_bytes() == Path(candidate).read_bytes():
        return
    new = json.loads(Path(candidate).read_text())
    def mismatches():
        import sqlite3
        stale = set()
        with sqlite3.connect(f'file:{Path(state) / "jobs.sqlite"}?mode=ro', uri=True) as db:
            columns = {r[1] for r in db.execute('PRAGMA table_info(jobs)')}
            tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if 'created_at' in columns:
                pending = ("AND id NOT IN (SELECT job_id FROM publications WHERE status NOT IN ('deployed','failed'))"
                           if 'publications' in tables else '')
                stale = {r[0] for r in db.execute("SELECT id FROM jobs WHERE julianday(created_at) < "
                                                "julianday('now','-48 hours') " + pending)}
        return [r[0] + ':' + str(r[1]) for r in rehearse.active_rows(state)
                if not (r[0] == 'jobs' and r[1] in stale) and r[3] and differs(r[3], new)]
    rehearse.wait_for_state(mismatches, 'policy change waits for stories captured under the old policy',
                           timeout=timeout)


def differs(bindings, new):
    if isinstance(bindings, list):
        return any(differs(b, new) for b in bindings)
    if isinstance(bindings, dict):
        valid_digests = {v for k, v in new.items() if k.endswith('policy_sha256')}
        return any((k == 'policy_sha256' and v not in valid_digests) or
                   (k in new and v != new[k]) or differs(v, new) for k, v in bindings.items())
    return False
