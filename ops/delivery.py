#!/usr/bin/env python3
"""Opt-in delivery alternatives and local byte/pack measurements. Default is off."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile
import time
import urllib.request


def manifest(root):
    root = Path(root)
    return {str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in root.rglob('*') if p.is_file()}


def measure(root, before=None, files=None):
    """No credentials, upload, fetch or deployment. Pack only the changed bytes."""
    root = Path(root).resolve()
    before = before or {}
    current = files or manifest(root)
    changed = [p for p, digest in current.items() if before.get(p) != digest]
    removed = sorted(set(before) - set(current))
    total = sum((root / p).stat().st_size for p in changed)
    started = time.monotonic()
    with tempfile.TemporaryDirectory(prefix='uutis-pack-measure-') as tmp:
        subprocess.run(['git', 'init', '--bare', '-q', tmp], check=True)
        objects = []
        unique = {}
        for name in changed:
            path = root / name
            obj = subprocess.check_output(['git', '--git-dir=' + tmp, 'hash-object', '-w', '--', str(path)]).decode().strip()
            objects.append(obj)
            unique.setdefault(obj, path)
        pack = Path(tmp) / 'measured.pack'
        with pack.open('wb') as stream:
            subprocess.run(['git', '--git-dir=' + tmp, 'pack-objects', '--stdout', '--delta-base-offset'],
                           input=('\n'.join(sorted(set(objects))) + '\n').encode(),
                           stdout=stream, stderr=subprocess.PIPE, check=True)
        packed = pack.stat().st_size
    text_sizes, binary = [], 0
    for path in unique.values():
        data = path.read_bytes()
        try:
            data.decode('utf-8')
            text_sizes.append(len(data))
        except UnicodeDecodeError:
            binary += 1
    batches, count, size = 0, 0, 0
    for length in text_sizes:
        if count and (count >= 100 or size + length > 2 * 1024**2):
            batches += 1; count = size = 0
        count += 1; size += length
    batches += bool(count)
    return {'changed_files': len(changed), 'deleted_files': len(removed), 'raw_bytes': total,
            'unique_changed_blobs': len(unique), 'unique_raw_bytes': sum(path.stat().st_size for path in unique.values()),
            'api_base64_bytes': sum(4 * ((path.stat().st_size + 2) // 3) for path in unique.values()), 'pack_bytes': packed,
            'local_pack_seconds': round(time.monotonic() - started, 3),
            'github_per_blob_minutes_at_75_per_minute': round(len(unique) / 75, 3),
            'github_bulk_requests_at_100_files': (len(changed) + 99) // 100,
            'current_github_bulk_requests_at_100_files_and_2mib': batches if len(text_sizes)>=20 else 0,
            'current_github_individual_blob_posts': binary if len(text_sizes)>=20 else len(unique),
            'wrangler_changed_bytes_upper_bound': sum(path.stat().st_size for path in unique.values()),
            'upload_minutes': None,
            'note': 'Pack size measured locally; transport/deployment time requires a separately authorized trial.'}


def readback(site, receipt, origin='https://uutistenlukija.fi'):
    """Compare EVERY deployed byte with the exact bundle, not just HTTP success."""
    from cutover.check_release import check
    check(site, receipt)
    for name, expected in receipt['files'].items():
        # Pages interprets _headers/_redirects rather than serving their bytes.
        if name in ('_headers', '_redirects'):
            continue
        path = '/' + name.removesuffix('index.html') if name.endswith('index.html') else '/' + name
        with urllib.request.urlopen(origin.rstrip('/') + path, timeout=30) as response:
            actual = hashlib.sha256(response.read()).hexdigest()
        if actual != expected:
            raise RuntimeError('Live bytes differ from exact bundle: ' + name)


def prepare_pack_commit(site, receipt, source, paths, *, repo_url, cache):
    """Upload a candidate ref as ONE git pack; existing publisher still owns main,
    workflow dispatch, deployment artifact binding and live readback.
    """
    if os.environ.get('UUTIS_DELIVERY_TRANSPORT', 'github-api') != 'git-pack':
        raise RuntimeError('git-pack delivery switch is off')
    from cutover.check_release import check
    from news_mvp.released import public_source_paths
    paths = public_source_paths(paths)
    check(site, receipt)
    site, source, cache = Path(site), Path(source), Path(cache)
    cache.mkdir(parents=True, exist_ok=True)
    repository = cache / 'repository.git'
    from ops.release import lock
    with lock(cache / 'transport.lock'):
        def git(*args, input=None):
            result = subprocess.run(['git', '--git-dir=' + str(repository),
                                     '-c', 'credential.helper=!gh auth git-credential', *args],
                                    input=input, capture_output=True, check=False)
            if result.returncode:
                raise RuntimeError('git-pack transport failed at ' + args[0])
            return result.stdout.decode().strip()
        if not repository.exists():
            subprocess.run(['git', 'init', '--bare', '-q', str(repository)], check=True)
        git('fetch', '--depth=1', repo_url, 'main')
        parent = git('rev-parse', 'FETCH_HEAD')
        with tempfile.TemporaryDirectory(prefix='uutis-index-', dir=cache) as tmp:
            index = Path(tmp) / 'index'
            env = dict(os.environ, GIT_INDEX_FILE=str(index), GIT_DIR=str(repository),
                       GIT_AUTHOR_NAME='Uutistenlukija', GIT_AUTHOR_EMAIL='publisher@uutistenlukija.fi',
                       GIT_COMMITTER_NAME='Uutistenlukija', GIT_COMMITTER_EMAIL='publisher@uutistenlukija.fi')
            def index_git(*args, input=None):
                proc = subprocess.run(['git', *args], env=env, input=input,
                                      capture_output=True, check=True)
                return proc.stdout.decode().strip()
            # Start empty: candidate ref contains exactly the same sources and
            # public bundle as the API path, including the reviewed workflows.
            index_git('read-tree', '--empty')
            entries = {name: source / name for name in paths}
            entries.update({'public/' + name: site / name for name in receipt['files']})
            entries['release/release.json'] = (json.dumps(receipt, ensure_ascii=False, indent=2) + '\n').encode()
            entries['.github/workflows/deploy.yml'] = source / 'ops/deploy.yml'
            entries['.github/workflows/source-validation.yml'] = source / 'ops/source-validation.yml'
            if (source / 'ops/preview.yml').is_file():
                entries['.github/workflows/preview.yml'] = source / 'ops/preview.yml'
            for name, data in entries.items():
                # Git reads one file directly; Python retains paths, never the
                # whole site. Only the small generated receipt uses stdin.
                blob = (git('hash-object', '-w', '--', str(data)) if isinstance(data, Path)
                        else git('hash-object', '-w', '--stdin', input=data))
                index_git('update-index', '--add', '--cacheinfo', '100644,' + blob + ',' + name)
            tree = index_git('write-tree')
            commit = index_git('commit-tree', tree, '-p', parent,
                               input=('Exact bundle from ' + receipt['source_commit'] + '\n').encode())
            check(site, receipt)
            # Pushing never moves main here. Its existing non-forced update and
            # dispatch checkpoint remain the sole production state machine.
            git('push', repo_url, commit + ':refs/heads/release-candidates/' + commit)
            return commit


def direct_upload(site, receipt, *, wrangler='wrangler', branch='main', commit=None):
    if os.environ.get('UUTIS_DELIVERY_TRANSPORT', 'github-api') != 'direct':
        raise RuntimeError('direct-upload delivery switch is off')
    if not os.environ.get('CLOUDFLARE_API_TOKEN') or not os.environ.get('CLOUDFLARE_ACCOUNT_ID'):
        raise RuntimeError('server-side account-scoped Cloudflare Pages Edit token is not provisioned')
    from cutover.check_release import check
    check(site, receipt)
    if not commit:
        raise ValueError('Direct upload requires the exact recorded bundle commit')
    subprocess.run([wrangler, 'pages', 'deploy', str(site), '--project-name=uutistenlukija-fi',
                    '--branch=' + branch, '--commit-hash=' + commit, '--commit-dirty=false'], check=True)
    # Do not signal success until production readback matches the approved bytes.
    if branch == 'main':
        readback(site, receipt)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('site', type=Path)
    p.add_argument('--before', type=Path, help='previous release.json')
    p.add_argument('--receipt', type=Path)
    a = p.parse_args()
    before = json.loads(a.before.read_text())['files'] if a.before else None
    files = json.loads(a.receipt.read_text())['files'] if a.receipt else None
    print(json.dumps(measure(a.site, before, files), indent=2))


if __name__ == '__main__':
    main()
